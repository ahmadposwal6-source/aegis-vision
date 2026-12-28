"""Policy documents and proposed actions of the assistant: reading files and understanding requests (F-10.2, F-10.3)."""

import io

import pytest
from pypdf import PdfWriter

from src.application.services.assistant_actions import ProposedAction, case_number, proposal_for
from src.application.services.policy_text import PASSAGE_CHARACTERS, is_policy_question, read_document, search_words
from src.domain.exceptions.domain_errors import ValidationFailed


def test_text_is_split_into_short_passages_without_losing_words() -> None:
    text = " ".join(f"Sentence number {n} about the gate." for n in range(200)) + " " + "x" * 2000
    pages, passages = read_document("gate.txt", text.encode())
    assert pages == 1 and all(0 < len(p.content) <= PASSAGE_CHARACTERS for p in passages)
    assert "".join("".join(p.content for p in passages).split()) == "".join(text.split())


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("a.exe", b"MZ", "DOCUMENT_TYPE_NOT_SUPPORTED"),
        ("a.txt", b"", "DOCUMENT_TOO_LARGE"),
        ("a.txt", b"   ", "DOCUMENT_HAS_NO_TEXT"),
        ("a.txt", b"\xff\xfe\x00", "DOCUMENT_UNREADABLE"),
        ("a.pdf", b"%PDF-1.7 broken", "DOCUMENT_UNREADABLE"),
    ],
)
def test_files_that_cannot_be_used_are_refused(name: str, data: bytes, code: str) -> None:
    with pytest.raises(ValidationFailed) as error:
        read_document(name, data)
    assert error.value.code == code


def test_scanned_and_encrypted_pdfs_are_refused() -> None:
    for password, code in ((None, "DOCUMENT_HAS_NO_TEXT"), ("secret", "DOCUMENT_ENCRYPTED")):
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        if password:
            writer.encrypt(password, algorithm="RC4-128")
        buffer = io.BytesIO()
        writer.write(buffer)
        with pytest.raises(ValidationFailed) as error:
            read_document("scan.pdf", buffer.getvalue())
        assert error.value.code == code


def test_policy_questions() -> None:
    assert is_policy_question("What does our SOP say about visitors after 10pm?")
    assert search_words("What is the evacuation procedure?") == "What is evacuation ?"
    for other in ("Summarize manual reports at the Main Gate", "Upload our SOP PDF", "How many alerts today?"):
        assert not is_policy_question(other), other


def test_only_a_clear_change_to_one_case_is_proposed() -> None:
    assert proposal_for("Close INC-000004 now") == ProposedAction("CHANGE_STATUS", to_status="RESOLVED")
    assert proposal_for("INC-000004 ko resolve kar do") == ProposedAction("CHANGE_STATUS", to_status="RESOLVED")
    assert proposal_for("Add a note to INC-4: Guard checked the gate") == ProposedAction(
        "ADD_NOTE", note="Guard checked the gate"
    )
    assert proposal_for("Dismiss or resolve INC-4") is None and proposal_for("Assign INC-4 to Ali") is None
    assert case_number("Close INC-000004") == 4 and case_number("Close INC-4 and INC-5") is None
