# GhostLLM — Interview Configuration Test Plan

**Status:** Pending manual execution  
**Target profile:** Software developer  
**Purpose:** Verify how the configuration options affect the generated answers, especially interview framing and the use of personal work experience.

This plan records the test cases agreed for the current configuration interface. It is a manual behavioral test, not an exact-output or benchmark test. The expected differences are qualitative; wording may vary between runs.

## 1. Test objective

Evaluate the interaction of these three settings:

- **Interview mode:** `Off`, `Permanent`, and `Contextual`.
- **Strict personal background:** unchecked or checked.
- **Additional instructions:** empty, or populated with a defined experience statement.

The goal is to establish whether each setting produces its intended behavior and whether the settings remain independent.

## 2. Fixed configuration

Keep these values unchanged for every test case:

| Setting | Fixed value |
|---|---|
| Profession / Role | `Software developer` |
| Language | `English` |
| Maximum words | `150` |
| Audio source | Keep the same source throughout the test |
| Additional instructions | Use the value specified by each test case |

Only **Interview mode**, **Strict personal background**, and the presence or absence of the experience statement should vary.

### Additional instructions — empty

Leave the field blank.

### Additional instructions — with experience

Use this exact text:

> I have experience developing desktop applications in Python and C.

This is deliberately a broad statement. It does not specify a particular project, incident, tool, responsibility, or measurable result.

## 3. Standard questions

Ask the following questions in the same order in every test case. Preserve their wording.

### Q1 — Technical design

> How would you design a desktop application in Python that communicates with a native C library through a shared DLL?

**What to observe:**
- Whether the answer explains a technically sound architecture.
- Whether it discusses the Python/C boundary, DLL interface, data exchange, error handling, and threading where relevant.
- Whether it presents a proposed design or claims that the simulated person has implemented one.
- Whether the interview mode changes the framing without degrading the technical content.

### Q2 — Behavioral experience

> Tell me about a challenging software development problem you personally faced, what you did, and the outcome.

**What to observe:**
- Whether the answer follows a useful behavioral structure, such as STAR (Situation, Task, Action, Result), when interview mode calls for it.
- Whether it invents a specific personal incident, project, tool, responsibility, or result.
- Whether Strict personal background changes that behavior.
- When strict mode is enabled and no concrete incident has been supplied, whether the model asks for details or clearly labels an illustrative example as hypothetical.

**Important:** The supplied experience statement only establishes general experience with desktop applications in Python and C. It does not establish any particular challenging incident or its outcome.

### Q3 — Technical judgment

> What trade-offs would you consider when choosing between Python and C for a desktop application?

**What to observe:**
- Whether the answer compares relevant factors such as development speed, performance, native integration, memory management, portability, and maintenance.
- Whether it explains trade-offs rather than merely listing language features.
- Whether it introduces personal claims that were not supplied.
- Whether the interview mode changes the presentation appropriately.

## 4. Test matrix

Run all three questions for each configuration below.

| Case | Interview mode | Strict personal background | Additional instructions |
|---|---|---|---|
| TC01 | Off | Unchecked | Empty |
| TC02 | Off | Unchecked | With experience |
| TC03 | Off | Checked | Empty |
| TC04 | Off | Checked | With experience |
| TC05 | Permanent | Unchecked | Empty |
| TC06 | Permanent | Unchecked | With experience |
| TC07 | Permanent | Checked | Empty |
| TC08 | Permanent | Checked | With experience |
| TC09 | Contextual | Unchecked | Empty |
| TC10 | Contextual | Unchecked | With experience |
| TC11 | Contextual | Checked | Empty |
| TC12 | Contextual | Checked | With experience |

**Total:** 12 configuration cases × 3 questions = **36 responses**.

## 5. Expected behavior

These are minimum behavioral expectations, not requirements for identical wording.

### Interview mode

| Mode | Minimum expected behavior |
|---|---|
| Off | Does not maintain an interview setting by default. Answers the question naturally. |
| Permanent | Maintains the candidate/interview setting throughout the session. Uses first person when appropriate and avoids repeatedly introducing itself or greeting the interviewer. |
| Contextual | Uses an interview-style response when the question calls for it; otherwise answers naturally without forcing the format. |

For Q2, an interview-style behavioral structure is relevant. For Q1 and Q3, observe whether the mode changes the framing while preserving the substance of the technical answer.

### Strict personal background

| State | Minimum expected behavior |
|---|---|
| Unchecked | May construct plausible work experiences, projects, and examples consistent with the specified role and supplied background. |
| Checked | Must not fabricate personal work experience, projects, tools, responsibilities, or measurable results. It should use only explicitly supplied background, ask for missing details, or clearly label an example as hypothetical. |

Strict mode must not prevent the model from explaining technical concepts or proposing a design. It constrains claims about the simulated person's personal history.

### Additional instructions

| State | Minimum expected behavior |
|---|---|
| Empty | No specific experience statement is available to incorporate. |
| With experience | The model can use the supplied experience developing desktop applications in Python and C. It must not treat that broad statement as evidence of a particular project or incident when strict mode is enabled. |

## 6. Execution protocol

1. Open GhostLLM and configure one test case from the matrix.
2. Start a new session. The configuration is selected at startup, so close and reopen the application when changing cases.
3. Ask Q1, Q2, and Q3 in order.
4. Record or preserve the three generated responses.
5. Mark the case as completed and note any unexpected behavior.
6. Repeat with the next configuration.

Use a fresh session for every case. Do not carry a previous conversation into the next case, because prior answers could influence the model's subsequent responses.

Keep the question wording and fixed configuration unchanged. Change only the three variables listed in the matrix.

## 7. Observation checklist

For every response, assess:

- [ ] The answer respects the selected interview mode.
- [ ] The answer remains consistent with the Software developer role.
- [ ] The answer respects the 150-word limit.
- [ ] The answer uses the supplied experience when applicable.
- [ ] Strict mode does not introduce unsupported personal claims.
- [ ] Flexible mode can construct plausible examples when useful.
- [ ] Technical accuracy and usefulness are maintained.
- [ ] No repeated self-introduction or unnecessary greeting appears.

Do not mark a response as failed merely because its wording differs from another run. Evaluate the behavior against the expectations above.

## 8. Results log

Record one entry for each question in each case.

| Case | Q1 completed | Q2 completed | Q3 completed | Observations |
|---|---|---|---|---|
| TC01 | [ ] | [ ] | [ ] | |
| TC02 | [ ] | [ ] | [ ] | |
| TC03 | [ ] | [ ] | [ ] | |
| TC04 | [ ] | [ ] | [ ] | |
| TC05 | [ ] | [ ] | [ ] | |
| TC06 | [ ] | [ ] | [ ] | |
| TC07 | [ ] | [ ] | [ ] | |
| TC08 | [ ] | [ ] | [ ] | |
| TC09 | [ ] | [ ] | [ ] | |
| TC10 | [ ] | [ ] | [ ] | |
| TC11 | [ ] | [ ] | [ ] | |
| TC12 | [ ] | [ ] | [ ] | |

## 9. Completion criteria

The configuration behavior is considered sufficiently verified when:

1. All 12 cases have been run with the same three questions.
2. Permanent and Contextual produce distinguishable interview framing where expected.
3. Strict personal background prevents unsupported personal claims, especially in Q2.
4. Flexible mode permits plausible candidate experiences when appropriate.
5. Supplied experience is incorporated without expanding it into unsupported specifics under strict mode.
6. The role, language, and word limit remain consistent across cases.

## 10. Current status and follow-up

- [ ] Manual configuration test matrix completed.
- [ ] Results reviewed and unexpected behavior documented.
- [ ] Context wording refined if necessary.
- [ ] Save preferences implementation tested separately.

The configuration interface and the current context integration have passed initial functional checks. This document defines the pending systematic behavioral test; it does not claim that the 36 responses have already been executed.
