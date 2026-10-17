from pdf2up.app import pdf_from_argv


def test_pdf_from_argv_takes_first_non_option_argument():
    assert pdf_from_argv(["main.py", "/tmp/a b.pdf"]) == "/tmp/a b.pdf"
    assert pdf_from_argv(["PDF Compositor", "-psn_0_12345", "x.pdf"]) == "x.pdf"


def test_pdf_from_argv_is_none_without_a_file():
    assert pdf_from_argv(["main.py"]) is None
    assert pdf_from_argv(["main.py", "-v"]) is None
