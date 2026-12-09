#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OVERLAY_EXPORTS
#include "overlay_api.h"
#include "internal.h"

#ifndef WDA_EXCLUDEFROMCAPTURE
#define WDA_EXCLUDEFROMCAPTURE 0x00000011
#endif

#define WM_OV_SET_VISIBLE (WM_APP + 1)
#define WM_OV_REDRAW_TEXT (WM_APP + 2)
#define WM_OV_SHUTDOWN    (WM_APP + 3)
#define WM_OV_SET_POSITION (WM_APP + 4)
#define WM_OV_SET_SIZE     (WM_APP + 5)
#define WM_OV_SET_OPACITY  (WM_APP + 6)

#define MAX_TEXT_BYTES (64 * 1024)

typedef struct {
    HWND hwnd;
    HANDLE thread;
    HANDLE ready_event;
    DWORD thread_id;
    volatile LONG initialized;
    volatile LONG shutting_down;

    CRITICAL_SECTION text_lock;
    int text_lock_ready;
    char text_utf8[MAX_TEXT_BYTES];
    char status_utf8[512];
    int state_code;

    OvConfig cfg;
} OverlayContext;

static OverlayContext g_ov = {0};

static const char* state_to_label(int state_code) {
    switch (state_code) {
        case OV_STATE_CAPTURING: return "[CAPTURING]";
        case OV_STATE_THINKING:  return "[THINKING]";
        case OV_STATE_STREAMING: return "[STREAMING]";
        case OV_STATE_ERROR:     return "[ERROR]";
        case OV_STATE_RESPONSE: return "[RESPONSE]";
        case OV_STATE_IDLE:
        default:                 return "[IDLE]";
    }
}

static void paint_overlay(HWND hwnd, HDC hdc) {
    RECT rc;
    GetClientRect(hwnd, &rc);

    HBRUSH bg_brush = CreateSolidBrush(RGB(18, 20, 26));
    FillRect(hdc, &rc, bg_brush);
    DeleteObject(bg_brush);

    HPEN border_pen = CreatePen(PS_SOLID, 1, RGB(60, 72, 92));
    HPEN old_pen = (HPEN)SelectObject(hdc, border_pen);
    HBRUSH old_brush = (HBRUSH)SelectObject(hdc, GetStockObject(HOLLOW_BRUSH));
    Rectangle(hdc, rc.left, rc.top, rc.right, rc.bottom);
    SelectObject(hdc, old_brush);
    SelectObject(hdc, old_pen);
    DeleteObject(border_pen);

    char local_copy[MAX_TEXT_BYTES];
    char local_status[512];
    int local_state = OV_STATE_IDLE;

    EnterCriticalSection(&g_ov.text_lock);
    memcpy(local_copy, g_ov.text_utf8, sizeof(local_copy));
    memcpy(local_status, g_ov.status_utf8, sizeof(local_status));
    local_state = g_ov.state_code;
    LeaveCriticalSection(&g_ov.text_lock);

    local_copy[MAX_TEXT_BYTES - 1] = '\0';
    local_status[sizeof(local_status) - 1] = '\0';

    wchar_t wide_buf[MAX_TEXT_BYTES];
    int wide_len = MultiByteToWideChar(CP_UTF8, 0, local_copy, -1, wide_buf, MAX_TEXT_BYTES);
    if (wide_len <= 0) {
        wcscpy_s(wide_buf, MAX_TEXT_BYTES, L"(UTF-8 decode error)");
    }

    const wchar_t* wide_header = L"GhostLLM";
    wchar_t wide_status[512] = L"";

    if (local_status[0] != '\0') {
        int status_len = MultiByteToWideChar(
            CP_UTF8, 0, local_status, -1, wide_status, 512
        );

        if (status_len <= 0) {
            wcscpy_s(wide_status, 512, L"(status error)");
        }
    }

    const wchar_t* shortcuts =
        L"Ctrl+Alt: F6 show/hide | F7 record/transcribe | F9 capture | F10 clear | ↑ ↓ ← → move | NumPad +/- resize | PgUp/PgDn opacity || Ctrl+Alt+Shift+F11: exit";
    SetBkMode(hdc, TRANSPARENT);

    HFONT font = CreateFontW(
        -16, 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE,
        DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
        CLEARTYPE_QUALITY, FIXED_PITCH | FF_MODERN, L"Consolas"
    );
    HFONT old_font = (HFONT)SelectObject(hdc, font);

    RECT title_rc = { rc.left + 12, rc.top + 8, rc.left + 100, rc.top + 30 };
    SetTextColor(hdc, RGB(120, 190, 255));
    DrawTextW(hdc, wide_header, -1, &title_rc, DT_LEFT | DT_SINGLELINE | DT_NOPREFIX);

    RECT status_rc = { rc.left + 108, rc.top + 8, rc.right - 12, rc.top + 30 };
    SetTextColor(hdc, RGB(170, 180, 195));
    DrawTextW(hdc, wide_status, -1, &status_rc,
        DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS | DT_NOPREFIX);

    RECT shortcuts_rc = {
        rc.left + 12,
        rc.bottom - 8,
        rc.right - 12,
        rc.bottom
    };

    RECT shortcuts_measure = shortcuts_rc;

    DrawTextW(
        hdc,
        shortcuts,
        -1,
        &shortcuts_measure,
        DT_LEFT | DT_TOP | DT_WORDBREAK | DT_NOPREFIX | DT_CALCRECT
    );

    int shortcuts_height =
        shortcuts_measure.bottom - shortcuts_measure.top;

    shortcuts_rc.top = rc.bottom - 8 - shortcuts_height;

    RECT body_rc = {
        rc.left + 12,
        rc.top + 34,
        rc.right - 12,
        shortcuts_rc.top - 8
    };

    if (local_state == OV_STATE_RESPONSE) {
        SetTextColor(hdc, RGB(130, 230, 170));
    } else {
        SetTextColor(hdc, RGB(230, 235, 242));
    }

    DrawTextW(
        hdc,
        wide_buf,
        -1,
        &body_rc,
        DT_LEFT | DT_TOP | DT_WORDBREAK | DT_EDITCONTROL | DT_NOPREFIX
    );

    SetTextColor(hdc, RGB(255, 210, 80));

    DrawTextW(
        hdc,
        shortcuts,
        -1,
        &shortcuts_rc,
        DT_LEFT | DT_TOP | DT_WORDBREAK | DT_NOPREFIX
    );

    SelectObject(hdc, old_font);
    DeleteObject(font);
}

static LRESULT CALLBACK overlay_wnd_proc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam) {
    switch (msg) {
        case WM_NCHITTEST: {
            if (g_ov.cfg.click_through) {
                return HTTRANSPARENT;
            }
            return DefWindowProcW(hwnd, msg, wparam, lparam);
        }

        case WM_PAINT: {
            PAINTSTRUCT ps;
            HDC hdc = BeginPaint(hwnd, &ps);

            RECT rc;
            GetClientRect(hwnd, &rc);
            int w = rc.right - rc.left;
            int h = rc.bottom - rc.top;

            if (w > 0 && h > 0) {
                HDC mem_dc = CreateCompatibleDC(hdc);
                HBITMAP mem_bm = CreateCompatibleBitmap(hdc, w, h);
                HBITMAP old_bm = (HBITMAP)SelectObject(mem_dc, mem_bm);

                paint_overlay(hwnd, mem_dc);
                BitBlt(hdc, 0, 0, w, h, mem_dc, 0, 0, SRCCOPY);

                SelectObject(mem_dc, old_bm);
                DeleteObject(mem_bm);
                DeleteDC(mem_dc);
            }

            EndPaint(hwnd, &ps);
            return 0;
        }

        case WM_OV_SET_POSITION: {
            const int* position = (const int*)lparam;
            if (!position) return 0;

            if (!SetWindowPos(
                hwnd, NULL,
                position[0], position[1],
                0, 0,
                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
            )) {
                return 0;
            }

            RECT rect = {0};
            if (GetWindowRect(hwnd, &rect)) {
                printf(
                    "[DPI DEBUG] After resize: x=%ld y=%ld width=%ld height=%ld\n",
                    rect.left,
                    rect.top,
                    rect.right - rect.left,
                    rect.bottom - rect.top
                );
            }
            return 1;
        }

        case WM_OV_SET_SIZE: {
            const int* size = (const int*)lparam;
            if (!size || size[0] <= 0 || size[1] <= 0) return 0;

            if (!SetWindowPos(
                hwnd, NULL,
                0, 0,
                size[0], size[1],
                SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE
            )) {
                return 0;
            }
            RECT rect = {0};
            if (GetWindowRect(hwnd, &rect)) {
                printf(
                    "[DPI DEBUG] After move: x=%ld y=%ld width=%ld height=%ld\n",
                    rect.left,
                    rect.top,
                    rect.right - rect.left,
                    rect.bottom - rect.top
                );
            }

            InvalidateRect(hwnd, NULL, TRUE);
            UpdateWindow(hwnd);

            return 1;
        }

        case WM_OV_SET_OPACITY: {
            LONG_PTR ex_style = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
            SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_LAYERED);

            return SetLayeredWindowAttributes(
                hwnd, 0, (BYTE)wparam, LWA_ALPHA
            );
        }

        case WM_OV_SET_VISIBLE: {
            int show = (int)wparam;
            ShowWindow(hwnd, show ? SW_SHOWNOACTIVATE : SW_HIDE);
            return 0;
        }

        case WM_OV_REDRAW_TEXT: {
            InvalidateRect(hwnd, NULL, FALSE);
            return 0;
        }

        case WM_OV_SHUTDOWN: {
            DestroyWindow(hwnd);
            return 0;
        }

        case WM_DESTROY: {
            PostQuitMessage(0);
            return 0;
        }

        case WM_HOTKEY: {
            int hk_id = (int)wparam;
            ov_internal_dispatch_hotkey(hk_id);
            return 0;
        }

        case WM_OV_REGISTER_HOTKEY: {
            UINT modifiers = (UINT)LOWORD(lparam);
            UINT virtual_key = (UINT)HIWORD(lparam);

            if (RegisterHotKey(hwnd, (int)wparam, modifiers, virtual_key)) {
                return 1;
            }

            return (LRESULT)GetLastError() + 1;
        }

        case WM_OV_UNREGISTER_HOTKEY: {
            if (UnregisterHotKey(hwnd, (int)wparam)) {
                return 1;
            }

            return (LRESULT)GetLastError() + 1;
        }

        default:
            return DefWindowProcW(hwnd, msg, wparam, lparam);
    }
}

static DWORD WINAPI overlay_thread_main(LPVOID param) {
    (void)param;

    DPI_AWARENESS_CONTEXT previous_context =
        SetThreadDpiAwarenessContext(
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        );

    if (previous_context == NULL) {
        printf("[DPI DEBUG] Failed to set Per-Monitor DPI Awareness\n");
    }

    HINSTANCE hinst = GetModuleHandleW(NULL);
    const wchar_t* class_name = L"GhostOverlayWindowClass";

    WNDCLASSEXW wc = {0};
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = overlay_wnd_proc;
    wc.hInstance = hinst;
    wc.lpszClassName = class_name;
    wc.hCursor = LoadCursorW(NULL, IDC_ARROW);

    if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) {
        SetEvent(g_ov.ready_event);
        return 1;
    }

    DWORD ex_style = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
    if (g_ov.cfg.topmost) {
        ex_style |= WS_EX_TOPMOST;
    }
    if (g_ov.cfg.click_through) {
        ex_style |= WS_EX_LAYERED | WS_EX_TRANSPARENT;
    }

    int width = g_ov.cfg.width > 0 ? g_ov.cfg.width : 520;
    int height = g_ov.cfg.height > 0 ? g_ov.cfg.height : 240;

    HWND hwnd = CreateWindowExW(
        ex_style,
        class_name,
        L"GhostOverlay",
        WS_POPUP,
        g_ov.cfg.x,
        g_ov.cfg.y,
        width,
        height,
        NULL,
        NULL,
        hinst,
        NULL
    );

    if (!hwnd) {
        SetEvent(g_ov.ready_event);
        return 1;
    }

    UINT window_dpi = GetDpiForWindow(hwnd);
    UINT system_dpi = GetDpiForSystem();

    printf(
        "[DPI DEBUG] Window DPI: %u | System DPI: %u\n",
        window_dpi,
        system_dpi
    );

    RECT window_rect = {0};
    RECT client_rect = {0};

    GetWindowRect(hwnd, &window_rect);
    GetClientRect(hwnd, &client_rect);

    printf(
        "[DPI DEBUG] Window: x=%ld y=%ld width=%ld height=%ld\n",
        window_rect.left,
        window_rect.top,
        window_rect.right - window_rect.left,
        window_rect.bottom - window_rect.top
    );

    printf(
        "[DPI DEBUG] Client: width=%ld height=%ld\n",
        client_rect.right - client_rect.left,
        client_rect.bottom - client_rect.top
    );

    if (g_ov.cfg.click_through) {
        if (!SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)) {
            DestroyWindow(hwnd);
            SetEvent(g_ov.ready_event);
            return 1;
        }
    }

    if (g_ov.cfg.exclude_from_capture) {
        SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE);
    }

    g_ov.hwnd = hwnd;
    InterlockedExchange(&g_ov.initialized, 1);
    SetEvent(g_ov.ready_event);
    if (InterlockedCompareExchange(&g_ov.shutting_down, 0, 0) == 1) {
        DestroyWindow(hwnd);
        g_ov.hwnd = NULL;
        InterlockedExchange(&g_ov.initialized, 0);
        return 0;
    }

    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }

    g_ov.hwnd = NULL;
    InterlockedExchange(&g_ov.initialized, 0);
    return 0;
}

int ov_init(const OvConfig* cfg) {
    if (!cfg) {
        return OV_ERR_INVALID_ARG;
    }
    if (InterlockedCompareExchange(&g_ov.initialized, 0, 0) == 1) {
        return OV_OK;
    }
    if (g_ov.thread || g_ov.ready_event || g_ov.text_lock_ready) {
        return OV_ERR_SHUTDOWN_FAILED;
    }
    memset(&g_ov, 0, sizeof(g_ov));
    g_ov.cfg = *cfg;
    g_ov.state_code = OV_STATE_IDLE;
    snprintf(g_ov.text_utf8, sizeof(g_ov.text_utf8), "Ventana lista. Esperando eventos...");
    g_ov.status_utf8[0] = '\0';

    InitializeCriticalSection(&g_ov.text_lock);
    g_ov.text_lock_ready = 1;

    g_ov.ready_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (!g_ov.ready_event) {
        DeleteCriticalSection(&g_ov.text_lock);
        g_ov.text_lock_ready = 0;
        return OV_ERR_INIT_FAILED;
    }

    g_ov.thread = CreateThread(NULL, 0, overlay_thread_main, NULL, 0, &g_ov.thread_id);
    if (!g_ov.thread) {
        CloseHandle(g_ov.ready_event);
        g_ov.ready_event = NULL;
        DeleteCriticalSection(&g_ov.text_lock);
        g_ov.text_lock_ready = 0;
        return OV_ERR_INIT_FAILED;
    }

    DWORD wait_result = WaitForSingleObject(g_ov.ready_event, 5000);

    if (wait_result != WAIT_OBJECT_0) {
        int shutdown_status = ov_shutdown();

        if (shutdown_status != OV_OK) {
            return shutdown_status;
        }

        return OV_ERR_INIT_FAILED;
    }

    CloseHandle(g_ov.ready_event);
    g_ov.ready_event = NULL;

    if (!g_ov.hwnd ||
        InterlockedCompareExchange(&g_ov.initialized, 0, 0) != 1) {

        int shutdown_status = ov_shutdown();

        if (shutdown_status != OV_OK) {
            return shutdown_status;
        }

        return OV_ERR_INIT_FAILED;
    }

    return OV_OK;
}

int ov_shutdown(void) {
    if (InterlockedExchange(&g_ov.shutting_down, 1) == 1 && !g_ov.thread) {
        return OV_OK;
    }

    ov_internal_unregister_all_hotkeys();

    if (g_ov.hwnd && g_ov.thread_id != 0) {
        PostMessageW(g_ov.hwnd, WM_OV_SHUTDOWN, 0, 0);
    }

    if (g_ov.thread) {
        DWORD wait_result = WaitForSingleObject(g_ov.thread, 5000);

        if (wait_result != WAIT_OBJECT_0) {
            return OV_ERR_SHUTDOWN_FAILED;
        }

        CloseHandle(g_ov.thread);
        g_ov.thread = NULL;
    }

    if (g_ov.ready_event) {
        CloseHandle(g_ov.ready_event);
        g_ov.ready_event = NULL;
    }

    if (g_ov.text_lock_ready) {
        DeleteCriticalSection(&g_ov.text_lock);
        g_ov.text_lock_ready = 0;
    }

    memset(&g_ov, 0, sizeof(g_ov));
    return OV_OK;
}

int ov_set_visible(int visible) {
    if (InterlockedCompareExchange(&g_ov.initialized, 0, 0) != 1 || !g_ov.hwnd) {
        return OV_ERR_NOT_INITIALIZED;
    }
    PostMessageW(g_ov.hwnd, WM_OV_SET_VISIBLE, (WPARAM)(visible ? 1 : 0), 0);
    return OV_OK;
}

int ov_set_position(int x, int y) {
    if (!ov_internal_is_initialized()) {
        return OV_ERR_NOT_INITIALIZED;
    }

    int position[2] = { x, y };

    if (!SendMessageW(
        g_ov.hwnd,
        WM_OV_SET_POSITION,
        0,
        (LPARAM)position
    )) {
        return OV_ERR_INIT_FAILED;
    }

    return OV_OK;
}

int ov_set_size(int width, int height) {
    if (width <= 0 || height <= 0) {
        return OV_ERR_INVALID_ARG;
    }
    if (!ov_internal_is_initialized()) {
        return OV_ERR_NOT_INITIALIZED;
    }

    int size[2] = { width, height };

    if (!SendMessageW(
        g_ov.hwnd,
        WM_OV_SET_SIZE,
        0,
        (LPARAM)size
    )) {
        return OV_ERR_INIT_FAILED;
    }

    return OV_OK;
}

int ov_set_opacity(int alpha) {
    if (alpha < 0 || alpha > 255) {
        return OV_ERR_INVALID_ARG;
    }
    if (!ov_internal_is_initialized()) {
        return OV_ERR_NOT_INITIALIZED;
    }

    if (!SendMessageW(
        g_ov.hwnd,
        WM_OV_SET_OPACITY,
        (WPARAM)alpha,
        0
    )) {
        return OV_ERR_INIT_FAILED;
    }

    return OV_OK;
}

int ov_set_text(const char* utf8_text, int state_code) {
    if (!utf8_text) {
        return OV_ERR_INVALID_ARG;
    }
    if (InterlockedCompareExchange(&g_ov.initialized, 0, 0) != 1 || !g_ov.hwnd) {
        return OV_ERR_NOT_INITIALIZED;
    }

    EnterCriticalSection(&g_ov.text_lock);
    size_t len = strlen(utf8_text);
    if (len >= MAX_TEXT_BYTES) {
        len = MAX_TEXT_BYTES - 1;
    }
    memcpy(g_ov.text_utf8, utf8_text, len);
    g_ov.text_utf8[len] = '\0';
    g_ov.state_code = state_code;
    LeaveCriticalSection(&g_ov.text_lock);

    PostMessageW(g_ov.hwnd, WM_OV_REDRAW_TEXT, 0, 0);
    return OV_OK;
}

int ov_set_status(const char* utf8_status) {
    if (!utf8_status) {
        return OV_ERR_INVALID_ARG;
    }

    if (InterlockedCompareExchange(&g_ov.initialized, 0, 0) != 1 || !g_ov.hwnd) {
        return OV_ERR_NOT_INITIALIZED;
    }

    EnterCriticalSection(&g_ov.text_lock);

    size_t len = strlen(utf8_status);
    if (len >= sizeof(g_ov.status_utf8)) {
        len = sizeof(g_ov.status_utf8) - 1;
    }

    memcpy(g_ov.status_utf8, utf8_status, len);
    g_ov.status_utf8[len] = '\0';

    LeaveCriticalSection(&g_ov.text_lock);

    PostMessageW(g_ov.hwnd, WM_OV_REDRAW_TEXT, 0, 0);
    return OV_OK;
}

HWND ov_internal_get_hwnd(void) {
    return g_ov.hwnd;
}

DWORD ov_internal_get_thread_id(void) {
    return g_ov.thread_id;
}

int ov_internal_is_initialized(void) {
    return InterlockedCompareExchange(&g_ov.initialized, 0, 0) == 1 && g_ov.hwnd != NULL;
}
