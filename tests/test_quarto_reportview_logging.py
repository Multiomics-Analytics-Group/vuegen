"""Test what QuartoReportView writes to the log while it sets up a report."""

import logging

from vuegen import report as r
from vuegen.quarto_reportview import QuartoReportView

LOGGER_NAME = "test_quarto_reportview_logging"


# Setting up a Quarto report must not leak the process environment to the log
def test_debug_log_of_quarto_setup_contains_no_environment_variable_but_path(
    tmp_path, monkeypatch, caplog
):
    # Given a secret in the environment and a report logging at DEBUG level
    monkeypatch.setenv("VUEGEN_TEST_SECRET_NAME", "vuegen-test-secret-value")
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    report = r.Report(title="Test Report", logger=logging.getLogger(LOGGER_NAME))

    # When a Quarto report view is set up for that report
    QuartoReportView(report=report, report_type=r.ReportType.HTML, output_dir=tmp_path)

    # Then the log names neither the secret nor its value
    assert "VUEGEN_TEST_SECRET_NAME" not in caplog.text
    assert "vuegen-test-secret-value" not in caplog.text
