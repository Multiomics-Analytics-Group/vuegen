"""Main API entry point for generating reports using VueGen."""

import logging
import shutil
import sys
from pathlib import Path

from .config_manager import ConfigManager
from .quarto_reportview import QuartoReportView
from .report import ReportType
from .streamlit_reportview import StreamlitReportView
from .utils import assert_enum_value, get_logger, load_yaml_config, write_yaml_config

# load_yaml_config is exported here too, next to the get_report it feeds, so
# that registering this module reaches every call the documentation makes.
__all__ = ["get_report", "load_yaml_config"]


def get_report(
    report_type: str,
    logger: logging.Logger | None = None,
    config_path: str | Path | None = None,
    dir_path: str | None = None,
    streamlit_autorun: bool = False,
    quarto_checks: bool = False,
    output_dir: Path | None = None,
    max_depth: int = 2,  # section and subsection folders
    exclude_file_types: list[str] | None = None,
) -> tuple[Path, str | Path]:
    """
    Generate and run a report based on the specified engine.

    Parameters
    ----------
    report_type : str
        The report type. It should be one of the values of the ReportType Enum.
    logger : logging.Logger, optional
        A logger object to track warnings, errors, and info messages. If not provided,
        a default logger will be created.
    config_path : str or Path, optional
        Path to the YAML configuration file.
    dir_path : str, optional
        Path to the directory from which to generate the configuration file.
    streamlit_autorun : bool, optional
        Whether to automatically run the Streamlit report after generation
        (default is False).
    quarto_checks : bool, optional
        Whether to perform checks for Quarto report generation for TeX and Chromium
        installation (default is False).
    output_dir : Path, optional
        The directory where the report folder will be generated.
        If not provided, the current directory will be used.
    max_depth : int, optional
        The maximum depth of the directory structure to consider when generating the
        report. The default is 2, which means it will include sections and subsections.
        The parater is only used when 'dir_path' is used.
    exclude_file_types : list of str, optional
        File extensions to exclude when scanning the input directory
        (e.g. ``["csv", "png"]``).  Both forms with and without a leading dot are
        accepted.  When the same file stem exists in multiple formats, excluded
        extensions are removed first; then, if duplicates remain, the format with the
        highest built-in priority is kept automatically.
        This parameter is only used when 'dir_path' is provided.

    Raises
    ------
    ValueError
        If neither 'config_path' nor 'directory' is provided.

    Returns
    -------
    tuple[Path, str | Path]
        The path to the generated report and the path to the configuration file.
    """
    if output_dir is None:
        output_dir = Path(".")
    else:
        output_dir = Path(output_dir)
        if output_dir.is_file():
            raise ValueError(
                "The output_dir parameter should be a directory, not a file."
            )
    # output_dir is created before the default logger, which puts its log
    # folder inside output_dir; the creation is logged once a logger exists.
    output_dir_is_new = not output_dir.exists()
    if output_dir_is_new:
        output_dir.mkdir(parents=True, exist_ok=True)

    # Initialize logger only if it's not provided
    if logger is None:
        _folder = "logs"
        if output_dir:
            _folder = output_dir / _folder
        logger, _ = get_logger("report", folder=_folder)

    if output_dir_is_new:
        logger.info("Created output directory: %s", output_dir)

    # Create the config manager object
    config_manager = ConfigManager(
        logger, max_depth=max_depth, exclude_file_types=exclude_file_types
    )

    if dir_path:
        # Generate configuration from the provided directory
        try:
            yaml_data, _ = config_manager.create_yamlconfig_fromdir(dir_path)
        except OSError as e:
            raise OSError(
                f"Could not build a report config from directory '{dir_path}': {e}"
            ) from e
        # yaml_data has under report a title created based on the directory name
        config_path = write_yaml_config(yaml_data, output_dir)
        logger.info("Configuration file generated at %s", config_path)

    # Load the YAML configuration file with the report metadata
    report_config = load_yaml_config(config_path)

    # Load report object and metadata
    try:
        report, _ = config_manager.initialize_report(report_config)
    except (KeyError, TypeError, ValueError) as e:
        source = (
            f"the config generated from directory '{dir_path}'"
            if dir_path
            else f"config file '{config_path}'"
        )
        raise ValueError(f"Invalid report definition in {source}: {e}") from e

    # Validate and convert the report type to its enum value
    report_type = assert_enum_value(ReportType, report_type, logger)

    # Create and run ReportView object based on its type
    if report_type == ReportType.STREAMLIT:
        report_dir = output_dir / "streamlit_report"
        sections_dir = report_dir / "sections"
        static_files_dir = report_dir / "static"
        st_report = StreamlitReportView(
            report=report,
            report_type=report_type,
            streamlit_autorun=streamlit_autorun,
            static_dir=static_files_dir,
            sections_dir=sections_dir,
        )
        st_report.generate_report()
        st_report.run_report()
    else:
        # Check if Quarto is installed
        if shutil.which("quarto") is None and not hasattr(
            sys, "_MEIPASS"
        ):  # ? and not getattr(sys, "frozen", False)
            msg = (
                "Quarto is not installed. Please install Quarto before generating this "
                "report type."
            )
            logger.error(msg)
            raise RuntimeError(msg)
        report_dir = output_dir / "quarto_report"
        static_files_dir = report_dir / "static"
        quarto_report = QuartoReportView(
            report=report,
            report_type=report_type,
            quarto_checks=quarto_checks,
            output_dir=report_dir,
            static_dir=static_files_dir,
        )
        quarto_report.generate_report()
        quarto_report.run_report()
    # ? Could be also the path to the report file for quarto based reports
    return report_dir, config_path
