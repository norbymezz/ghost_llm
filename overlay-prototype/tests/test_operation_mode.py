
import unittest

from orchestrator.operation_mode import (
    DEACTIVATION_PHRASE,
    ACTIVATION_PHRASE,
    ModeAction,
    OperationMode,
    OperationModeDetector,
)


class OperationModeDetectorTests(unittest.TestCase):
    def setUp(self):
        self.detector = OperationModeDetector()

    def test_initial_mode_is_conversation(self):
        self.assertEqual(
            self.detector.mode,
            OperationMode.CONVERSATION,
        )

    def test_activation_phrase_is_detected(self):
        action = self.detector.detect_final_utterance(
            ACTIVATION_PHRASE
        )

        self.assertEqual(action, ModeAction.ACTIVATED)

    def test_activation_detection_does_not_change_mode(self):
        self.detector.detect_final_utterance(ACTIVATION_PHRASE)

        self.assertEqual(
            self.detector.mode,
            OperationMode.CONVERSATION,
        )

    def test_confirm_activation_changes_mode(self):
        self.detector.confirm_activation()

        self.assertEqual(
            self.detector.mode,
            OperationMode.OPERATIONAL,
        )

    def test_deactivation_phrase_is_detected_only_in_operational_mode(self):
        self.detector.confirm_activation()

        action = self.detector.detect_final_utterance(
            DEACTIVATION_PHRASE
        )

        self.assertEqual(action, ModeAction.DEACTIVATED)

    def test_deactivation_detection_does_not_change_mode(self):
        self.detector.confirm_activation()

        self.detector.detect_final_utterance(DEACTIVATION_PHRASE)

        self.assertEqual(
            self.detector.mode,
            OperationMode.OPERATIONAL,
        )

    def test_confirm_deactivation_changes_mode(self):
        self.detector.confirm_activation()
        self.detector.confirm_deactivation()

        self.assertEqual(
            self.detector.mode,
            OperationMode.CONVERSATION,
        )

    def test_activation_phrase_is_ignored_in_operational_mode(self):
        self.detector.confirm_activation()

        action = self.detector.detect_final_utterance(
            ACTIVATION_PHRASE
        )

        self.assertEqual(action, ModeAction.NONE)

    def test_deactivation_phrase_is_ignored_in_conversation_mode(self):
        action = self.detector.detect_final_utterance(
            DEACTIVATION_PHRASE
        )

        self.assertEqual(action, ModeAction.NONE)

    def test_unrelated_utterance_returns_none(self):
        action = self.detector.detect_final_utterance(
            "Abrí el bloc de notas"
        )

        self.assertEqual(action, ModeAction.NONE)

    def test_activation_accepts_case_and_punctuation_variations(self):
        action = self.detector.detect_final_utterance(
            "Manejador de Office, ¿PUEDES VENIR?"
        )

        self.assertEqual(action, ModeAction.ACTIVATED)

    def test_activation_accepts_accents_and_whitespace_variations(self):
        action = self.detector.detect_final_utterance(
            "  manejador de office puedes venir  "
        )

        self.assertEqual(action, ModeAction.ACTIVATED)

    def test_activation_does_not_match_partial_phrase(self):
        action = self.detector.detect_final_utterance(
            "Manejador de office"
        )

        self.assertEqual(action, ModeAction.NONE)

    def test_activation_does_not_match_phrase_inside_sentence(self):
        action = self.detector.detect_final_utterance(
            "Creo que manejador de office puedes venir mañana"
        )

        self.assertEqual(action, ModeAction.NONE)

    def test_deactivation_accepts_punctuation_variations(self):
        self.detector.confirm_activation()

        action = self.detector.detect_final_utterance(
            "OFFICE MANAGER, TOMATELAS."
        )

        self.assertEqual(action, ModeAction.DEACTIVATED)

    def test_deactivation_does_not_match_partial_phrase(self):
        self.detector.confirm_activation()

        action = self.detector.detect_final_utterance(
            "Office manager"
        )

        self.assertEqual(action, ModeAction.NONE)

    def test_deactivation_does_not_match_phrase_inside_sentence(self):
        self.detector.confirm_activation()

        action = self.detector.detect_final_utterance(
            "Office manager tomatelas y cerrá la ventana"
        )

        self.assertEqual(action, ModeAction.NONE)


if __name__ == "__main__":
    unittest.main()
