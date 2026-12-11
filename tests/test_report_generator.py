"""Test get_report, the entry point that builds a report from a directory."""

from vuegen.report_generator import get_report


# get_report creates its own logger when it is not given one
def test_get_report_without_logger_creates_a_new_output_dir(tmp_path, monkeypatch):
    # Given a directory with one section and a new output_dir, and no logger
    monkeypatch.chdir(tmp_path)
    subsection_dir = tmp_path / "results" / "1_Section" / "1_Subsection"
    subsection_dir.mkdir(parents=True)
    (subsection_dir / "1_notes.md").write_text("Some notes.\n")
    output_dir = tmp_path / "new_output_dir"

    # When a Streamlit report is generated from that directory
    report_dir, _config_path = get_report(
        report_type="streamlit",
        dir_path=str(tmp_path / "results"),
        output_dir=output_dir,
        logger=None,
    )

    # Then the output_dir is created and holds the report and the default log
    assert output_dir.is_dir()
    assert report_dir == output_dir / "streamlit_report"
    assert report_dir.is_dir()
    assert any((output_dir / "logs").iterdir())
