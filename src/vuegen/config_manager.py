"""ConfigManage creates configuration files from folders and can create components
for reports from YAML config files.
"""

import json
import logging
import os
from collections import defaultdict
from pathlib import Path

from . import report as r
from .utils import assert_enum_value, get_logger, is_pyvis_html

DESCRIPTION_FILE_NAME = "description.md"


def is_description_file(file_path: Path) -> bool:
    """
    Checks whether a file is a description file, which is used to describe the
    report, section or subsection it is placed in, and therefore must not be
    added as a separate (markdown) component.

    Parameters
    ----------
    file_path : Path
        The file path to check.

    Returns
    -------
    bool
        True if the file is a description file, False otherwise.
    """
    return file_path.name.lower() == DESCRIPTION_FILE_NAME


def split_numprefix(name: str) -> tuple[int | None, str]:
    """
    Splits a leading numbering prefix from a file or directory name. The prefix
    can be written with or without a trailing dot, i.e. both ``1_Section`` and
    ``1._Section`` are recognized.

    Parameters
    ----------
    name : str
        The file or directory name to split.

    Returns
    -------
    tuple[int | None, str]
        The number of the prefix (None if the name has no numbering prefix) and
        the name without the prefix (the full name if there is no prefix).
    """
    prefix, sep, rest = name.partition("_")
    number = prefix.rstrip(".")
    if sep and number.isdigit():
        return int(number), rest
    return None, name


class ConfigManager:
    """
    Class for handling metadata of reports from YAML config file and creating report
    objects.
    """

    def __init__(
        self,
        logger: logging.Logger | None = None,
        max_depth: int = 2,
        exclude_file_types: list[str] | None = None,
    ):
        """
        Initializes the ConfigManager with a logger.

        Parameters
        ----------
        logger : logging.Logger, optional
            A logger instance for the class.
            If not provided, a default logger will be created.
        max_depth : int, optional
            The maximum depth of the directory structure to consider when generating
            the report config from a directory.
            The default is 2, which means it will include sections and subsections.
        exclude_file_types : list of str, optional
            File extensions to exclude when scanning directories (e.g.
            ``["csv", "png"]`` or ``[".csv", ".png"]``).  Both forms with and without a
            leading dot are accepted.  When the same file stem exists in multiple
            formats the excluded extensions are removed first; then, if more than one
            format still remains, the format with the highest built-in priority is kept
            automatically.
        """
        if logger is None:
            logger, _ = get_logger("report")
        self.logger = logger
        self.max_depth = max_depth
        # Normalise to lower-case extensions that always start with a dot.
        if exclude_file_types:
            self.exclude_file_types: list[str] = [
                ext if ext.startswith(".") else f".{ext}"
                for ext in (e.lower() for e in exclude_file_types)
            ]
        else:
            self.exclude_file_types = []

    def _create_title(self, name: str, is_dir: bool = False) -> str:
        """
        Infers a title from a file or directory name, removing leading numeric
        prefixes.

        Parameters
        ----------
        name : str
            The file or directory name to infer the title from.
        is_dir : bool, optional
            Whether the name belongs to a directory. Directory names have no
            extension, so nothing is stripped after a dot (e.g. ``Test._Species``
            stays ``Test. Species`` instead of becoming ``Test``).
            The default is False, i.e. the name is treated as a file name.

        Returns
        -------
        str
            A title generated from the file or directory name.
        """
        # Only file names carry an extension which should not end up in the title
        name = name if is_dir else os.path.splitext(name)[0]
        # Remove leading numbers and underscores if they exist. Any other dot is
        # kept, as it can be part of the name, e.g. an abbreviation.
        _, title = split_numprefix(name)
        return title.replace("_", " ").title()

    # Priority order used when deduplicating files that share the same stem.
    # Extensions listed earlier are preferred over those listed later.
    _DEDUP_PRIORITY: tuple[str] = (
        ".json",  # interactive plotly / altair
        ".html",  # interactive network / HTML content
        ".xlsx",  # Excel spreadsheet (preferred over plain-text tabular)
        ".xls",
        ".parquet",
        ".cyjs",  # Cytoscape network
        ".graphml",
        ".gexf",
        ".gml",
        ".csv",
        ".txt",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
    )

    def _filter_files_by_type(self, files: list[Path]) -> list[Path]:
        """
        Filter *file* paths according to the configured exclusions and deduplication
        rules.  Directory entries are returned unchanged.

        The method performs two passes:

        1. **Exclusion** – any file whose extension (lower-case) appears in
           ``self.exclude_file_types`` is dropped and a debug message is logged.
        2. **Deduplication** – when two or more files share the same stem *and* are
           all supported formats, only the file whose extension has the highest
           priority in :attr:`_DEDUP_PRIORITY` is kept; the others are logged and
           dropped.  Files whose extension is not in ``_DEDUP_PRIORITY`` are always
           kept.

        Parameters
        ----------
        files : list of Path
            Candidate file paths (may include directories; those are passed through
            without modification).

        Returns
        -------
        list of Path
            The filtered list, preserving the original order of the kept entries.
        """
        kept: list[Path] = []
        skipped_for_dedup: list[Path] = []

        # --- pass 1: exclusion ---
        after_exclusion: list[Path] = []
        for path in files:
            if path.is_dir():
                after_exclusion.append(path)
                continue
            if path.suffix.lower() in self.exclude_file_types:
                self.logger.debug("Excluding file (type excluded): %s", path)
                continue
            after_exclusion.append(path)

        # --- pass 2: deduplication (files only) ---
        # Build a mapping stem -> list[Path] for files that have a priority entry.
        stem_map: dict[str, list[Path]] = defaultdict(list)
        non_priority: list[Path] = []  # dirs or files not in _DEDUP_PRIORITY

        for path in after_exclusion:
            if path.is_dir():
                non_priority.append(path)
            elif path.suffix.lower() in self._DEDUP_PRIORITY:
                stem_map[path.stem].append(path)
            else:
                # files not in _DEDUP_PRIORITY are always kept
                non_priority.append(path)

        # For each stem group, keep only the highest-priority extension.
        priority_index = {ext: i for i, ext in enumerate(self._DEDUP_PRIORITY)}
        for candidates in stem_map.values():
            if len(candidates) == 1:
                kept.append(candidates[0])
            else:
                best = min(
                    candidates,
                    key=lambda p: priority_index.get(
                        p.suffix.lower(), len(self._DEDUP_PRIORITY)
                    ),
                )
                for candidate in candidates:
                    if candidate != best:
                        self.logger.info(
                            "Skipping '%s' in favour of '%s' "
                            "(same stem, lower priority).",
                            candidate.name,
                            best.name,
                        )
                        skipped_for_dedup.append(candidate)
                kept.append(best)

        # Re-merge and restore original ordering
        kept_set = set(kept) | set(non_priority)
        result = [p for p in after_exclusion if p in kept_set]
        return result

    def _create_component_config_fromfile(self, file_path: Path) -> dict[str, str]:
        """
        Infers a component config from a file, including component type, plot type,
        and additional fields.

        Parameters
        ----------
        file_path : Path
            The file path to analyze.

        Returns
        -------
        component_config : Dict[str, str]
            A dictionary containing inferred component configuration.
        """
        file_ext = file_path.suffix.lower()
        component_config = {}

        # A .md file whose stem matches another file in the same directory
        # is treated as a caption file, not a standalone Markdown component.
        if file_ext == ".md":
            sibling_non_md = [
                p
                for p in file_path.parent.iterdir()
                if p.stem == file_path.stem
                and p.suffix.lower() != ".md"
                and p.is_file()
            ]
            if sibling_non_md:
                return None

        # Add title, file path, and description
        component_config["title"] = self._create_title(file_path.name)
        component_config["file_path"] = (
            file_path.resolve().as_posix()
        )  # ! needs to be posix for all OS support
        component_config["description"] = ""
        # Populate caption from a companion .md file when the current file is
        # not itself a markdown file.
        if file_ext != ".md":
            component_config["caption"] = self._read_caption_file(file_path)
        else:
            component_config["caption"] = ""

        # Infer component config
        if file_ext in [
            r.DataFrameFormat.CSV.value_with_dot,
            r.DataFrameFormat.TXT.value_with_dot,
        ]:
            # Check for CSVNetworkFormat keywords
            if "edgelist" in file_path.stem.lower():
                component_config["component_type"] = r.ComponentType.PLOT.value
                component_config["plot_type"] = r.PlotType.INTERACTIVE_NETWORK.value
                component_config["csv_network_format"] = (
                    r.CSVNetworkFormat.EDGELIST.value
                )
            elif "adjlist" in file_path.stem.lower():
                component_config["component_type"] = r.ComponentType.PLOT.value
                component_config["plot_type"] = r.PlotType.INTERACTIVE_NETWORK.value
                component_config["csv_network_format"] = (
                    r.CSVNetworkFormat.ADJLIST.value
                )
            # Fill the config with dataframe content
            else:
                component_config["component_type"] = r.ComponentType.DATAFRAME.value
                component_config["file_format"] = (
                    r.DataFrameFormat.CSV.value
                    if file_ext == r.DataFrameFormat.CSV.value_with_dot
                    else r.DataFrameFormat.TXT.value
                )
                component_config["delimiter"] = (
                    "," if file_ext == r.DataFrameFormat.CSV.value_with_dot else "\\t"
                )
        # Check other DataframeFormats than csv and txt
        elif file_ext in [
            fmt.value_with_dot
            for fmt in r.DataFrameFormat
            if fmt not in [r.DataFrameFormat.CSV, r.DataFrameFormat.TXT]
        ]:
            component_config["component_type"] = r.ComponentType.DATAFRAME.value
            component_config["file_format"] = next(
                fmt.value for fmt in r.DataFrameFormat if fmt.value_with_dot == file_ext
            )
        elif file_ext == ".html":
            if is_pyvis_html(file_path):
                component_config["component_type"] = r.ComponentType.PLOT.value
                component_config["plot_type"] = r.PlotType.INTERACTIVE_NETWORK.value
            else:
                component_config["component_type"] = r.ComponentType.HTML.value
        # Check for network formats
        elif file_ext in [fmt.value_with_dot for fmt in r.NetworkFormat]:
            component_config["component_type"] = r.ComponentType.PLOT.value
            if file_ext in [
                r.NetworkFormat.PNG.value_with_dot,
                r.NetworkFormat.JPG.value_with_dot,
                r.NetworkFormat.JPEG.value_with_dot,
                r.NetworkFormat.SVG.value_with_dot,
            ]:
                component_config["plot_type"] = r.PlotType.STATIC.value
            else:
                component_config["plot_type"] = r.PlotType.INTERACTIVE_NETWORK.value
        # Check for interactive plots
        elif file_ext == ".json":
            component_config["component_type"] = r.ComponentType.PLOT.value
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    json_data = json.load(f)
                if "$schema" in json_data:
                    component_config["plot_type"] = r.PlotType.ALTAIR.value
                else:
                    component_config["plot_type"] = r.PlotType.PLOTLY.value
            except Exception as e:
                self.logger.warning(
                    "Could not parse JSON file %s (%s: %s). Its plot type is set "
                    "to 'unknown'; check that the file is valid Plotly or Altair "
                    "JSON.",
                    file_path,
                    type(e).__name__,
                    e,
                    exc_info=True,
                )
                component_config["plot_type"] = "unknown"
        elif file_ext == ".md":
            component_config["component_type"] = r.ComponentType.MARKDOWN.value
        else:
            if not file_ext:
                # hidden files starting with a dot
                file_ext = file_path.name
            self.logger.error(
                "Unsupported file extension: %s. Skipping file: %s", file_ext, file_path
            )
            return None

        return component_config

    def _sort_paths_by_numprefix(self, paths: list[Path]) -> list[Path]:
        """
        Sorts a list of Paths by numeric prefixes in their names, placing non-numeric
        items at the end.

        Parameters
        ----------
        paths : List[Path]
            The list of Path objects to sort.

        Returns
        -------
        List[Path]
            The sorted list of Path objects.
        """

        def get_sort_key(path: Path) -> tuple:
            number, _ = split_numprefix(path.name)
            if number is None:
                # Non-numeric prefixes go to the end
                number = float("inf")
            return number, path.name.lower()

        return sorted(paths, key=get_sort_key)

    def _read_caption_file(self, file_path: Path) -> str:
        """
        Reads the content of a companion markdown caption file if it exists.

        A caption file has the same stem as ``file_path`` but with a ``.md``
        extension and must reside in the same directory.

        Parameters
        ----------
        file_path : Path
            The data or plot file whose companion caption file is sought.

        Returns
        -------
        str
            Content of the companion ``.md`` file if found, otherwise an empty string.
        """
        caption_file = file_path.with_suffix(".md")
        if caption_file.exists():
            try:
                return caption_file.read_text().strip()
            except (OSError, UnicodeDecodeError) as e:
                raise OSError(
                    f"Could not read caption file '{caption_file}' for "
                    f"'{file_path}': {e}. Check its permissions and that it is "
                    "a UTF-8 text file."
                ) from e
        return ""

    def _read_description_file(self, folder_path: Path) -> str:
        """
        Reads the content of a description.md file if it exists in the given folder.

        Parameters
        ----------
        folder_path : Path
            Path to the folder where description.md might be located. File name is
            case-insensitive, so Description.md, DESCRIPTION.MD, etc. will also be
            recognized.

        Returns
        -------
        str
            Content of the description.md file if found, otherwise an empty string.

        Raises
        ------
        ValueError
            If the provided path is not a directory.
        """
        if not folder_path.is_dir():
            raise ValueError(f"Provided path is not a directory: {folder_path}")
        for candidate in sorted(folder_path.iterdir()):
            if candidate.is_file() and is_description_file(candidate):
                try:
                    ret = candidate.read_text().strip()
                except (OSError, UnicodeDecodeError) as e:
                    raise OSError(
                        f"Could not read description file '{candidate}': {e}. "
                        "Check its permissions and that it is a UTF-8 text file."
                    ) from e
                return f"{ret}\n"
        return ""

    def _read_home_image_file(self, folder_path: Path) -> str:
        """
        Looks for an image file named 'home_image' with any supported image extension
        in the given folder.

        Parameters
        ----------
        folder_path : Path
            Path to the folder where the 'home_image' file might be located.

        Returns
        -------
        str
            Path to the 'home_image' image file as a string if found, otherwise an
            empty string.
        """
        for image_format in r.ImageFormat:
            candidate = folder_path / f"home_image{image_format.value_with_dot}"
            if candidate.exists() and candidate.is_file():
                return str(candidate)
        return ""

    def _create_subsect_config_fromdir(
        self, subsection_dir_path: Path, level: int = 2
    ) -> dict[str, str | list[dict]]:
        """
        Creates subsection config from a directory.

        Parameters
        ----------
        subsection_dir_path : Path
            Path to the subsection directory.

        Returns
        -------
        Dict[str, Union[str, List[Dict]]]
            The subsection config.
        """
        # Sort files by number prefix, then apply exclusion/deduplication
        sorted_files = self._filter_files_by_type(
            self._sort_paths_by_numprefix(list(subsection_dir_path.iterdir()))
        )
        components = []
        for file in sorted_files:
            if file.is_file():
                # The description file is rendered as the subsection description.
                # Nested folders have no description of their own, so their
                # description file is dropped.
                if is_description_file(file):
                    self.logger.debug(
                        "Not adding description file as component: %s", file
                    )
                    continue
                component_config = self._create_component_config_fromfile(file)
                # Skip unsupported files
                if component_config is None:
                    continue
                # Add component config to list
                components.append(component_config)
            elif file.is_dir():
                if level >= self.max_depth:
                    self.logger.warning(
                        "Subsection nesting level exceeded: %s. Skipping.", file.name
                    )
                    continue
                # components are added to subsection
                # ! Alternatively, one could add (sub-)sections to the subsection
                # ? Then one could remove differentiation between sections and
                # ? subsections
                nested_components = self._create_subsect_config_fromdir(file, level + 1)
                components.extend(nested_components["components"])

        subsection_config = {
            "title": self._create_title(subsection_dir_path.name, is_dir=True),
            "description": self._read_description_file(subsection_dir_path),
            "components": components,
        }
        return subsection_config

    def _create_sect_config_fromdir(
        self, section_dir_path: Path
    ) -> dict[str, str | list[dict]]:
        """
        Creates section config from a directory.

        Parameters
        ----------
        section_dir_path : Path
            Path to the section directory.

        Returns
        -------
        Dict[str, Union[str, List[Dict]]]
            The section config.
        """
        # Sort subsections by number prefix, then apply exclusion/deduplication
        sorted_subsections = self._filter_files_by_type(
            self._sort_paths_by_numprefix(list(section_dir_path.iterdir()))
        )

        subsections = []
        components = []
        for subsection_dir in sorted_subsections:
            if subsection_dir.is_dir():
                subsections.append(self._create_subsect_config_fromdir(subsection_dir))
            else:
                file_in_subsection_dir = (
                    subsection_dir  # ! maybe take more generic names?
                )
                # The description file is rendered as the section description
                if is_description_file(file_in_subsection_dir):
                    self.logger.debug(
                        "Not adding description file as component: %s",
                        file_in_subsection_dir,
                    )
                    continue
                component_config = self._create_component_config_fromfile(
                    file_in_subsection_dir
                )
                if component_config is not None:
                    components.append(component_config)

        section_config = {
            "title": self._create_title(section_dir_path.name, is_dir=True),
            "description": self._read_description_file(section_dir_path),
            "subsections": subsections,
            "components": components,
        }
        return section_config

    def create_yamlconfig_fromdir(
        self, base_dir: str
    ) -> tuple[dict[str, str | list[dict]], Path]:
        """
        Generates a YAML-compatible config file from a directory. It also returns the
        resolved folder path.

        Parameters
        ----------
        base_dir : str
            The base directory containing section and subsection folders.

        Returns
        -------
        Tuple[Dict[str, Union[str, List[Dict]]], Path]
            The YAML config and the resolved directory path.
        """
        # Get absolute path from base directory
        base_dir_path = Path(base_dir)

        # Generate the YAML config
        yaml_config = {
            "report": {
                # This will be used for the home section of a report
                "title": self._create_title(base_dir_path.name, is_dir=True),
                "description": self._read_description_file(base_dir_path),
                "graphical_abstract": self._read_home_image_file(base_dir_path),
                "logo": "",
            },
            "sections": [],
        }

        # Sort sections by their number prefix, then apply exclusion/deduplication
        sorted_sections = self._filter_files_by_type(
            self._sort_paths_by_numprefix(list(base_dir_path.iterdir()))
        )

        main_section_config = {
            "title": self._create_title(base_dir_path.name, is_dir=True),
            "description": "",
            "components": [],
        }

        # Generate sections and subsections config
        for section_dir in sorted_sections:
            if section_dir.is_dir():
                yaml_config["sections"].append(
                    self._create_sect_config_fromdir(section_dir)
                )
            # could be single plots?
            else:
                file_in_main_section_dir = section_dir
                if (
                    is_description_file(file_in_main_section_dir)
                    or "home_image" in file_in_main_section_dir.name.lower()
                ):
                    continue  # Skip description file and home_image in the main section
                component_config = self._create_component_config_fromfile(
                    file_in_main_section_dir
                )
                if component_config is not None:
                    main_section_config["components"].append(component_config)

        if main_section_config["components"]:
            # If components were added to the main section, i.e. there were components
            # found in the main report directory, add it to the first position of the
            # list of sections
            yaml_config["sections"].insert(0, main_section_config)

        return yaml_config, base_dir_path

    def initialize_report(self, config: dict) -> tuple[r.Report, dict]:
        """
        Extracts report metadata from a YAML config file and returns a Report object and
        the raw metadata.

        Parameters
        ----------
        config : dict
            The report metadata obtained from a YAML config file.

        Returns
        -------
        report, config : tuple[Report, dict]
            A tuple containing the Report object created from the YAML config file and
            the raw metadata dictionary.

        Raises
        ------
        FileNotFoundError
            If the specified file does not exist.
        ValueError
            If the YAML config file is corrupted or contains missing/invalid values.
        """
        # Create a Report object from metadata
        try:
            report_title = config["report"]["title"]
        except (KeyError, TypeError) as e:
            raise ValueError(
                "The report config is missing the required 'report' -> 'title' "
                "entry. Add a 'report:' block with a 'title:' to the YAML file."
            ) from e

        report = r.Report(
            title=report_title,
            logger=self.logger,
            sections=[],
            description=config["report"].get("description"),
            graphical_abstract=config["report"].get("graphical_abstract"),
            logo=config["report"].get("logo"),
        )

        # Create sections and subsections
        for section_data in config.get("sections", []):
            section = self._create_section(section_data)
            report.sections.append(section)

        self.logger.info(
            "Report '%s' initialized with %d sections.",
            report.title,
            len(report.sections),
        )
        return report, config

    def _create_section(self, section_data: dict) -> r.Section:
        """
        Creates a Section object from a dictionary of section data.

        Parameters
        ----------
        section_data : dict
            A dictionary containing section metadata.

        Returns
        -------
        section : Section
            A Section object populated with the provided metadata.
        """
        try:
            section_title = section_data["title"]
        except KeyError as e:
            raise ValueError(
                "A section in the report config is missing the required key "
                f"'title' (section keys found: {sorted(section_data, key=str)})."
            ) from e

        # Initialize the Section object
        section = r.Section(
            title=section_title,
            subsections=[],
            description=section_data.get("description"),
        )

        for component_data in section_data.get("components", []):
            component = self._create_component(component_data)
            section.components.append(component)

        # Create subsections
        for subsection_data in section_data.get("subsections", []):
            subsection = self._create_subsection(subsection_data)
            section.subsections.append(subsection)

        return section

    def _create_subsection(self, subsection_data: dict) -> r.Subsection:
        """
        Creates a Subsection object from a dictionary of subsection data.

        Parameters
        ----------
        subsection_data : dict
            A dictionary containing subsection metadata.

        Returns
        -------
        subsection : Subsection
            A Subsection object populated with the provided metadata.
        """
        try:
            subsection_title = subsection_data["title"]
        except KeyError as e:
            raise ValueError(
                "A subsection in the report config is missing the required key "
                f"'title' (subsection keys found: {sorted(subsection_data, key=str)})."
            ) from e

        # Initialize the Subsection object
        subsection = r.Subsection(
            title=subsection_title,
            components=[],
            description=subsection_data.get("description"),
        )

        # Create components
        for component_data in subsection_data.get("components", []):
            component = self._create_component(component_data)
            subsection.components.append(component)

        return subsection

    def _create_component(self, component_data: dict) -> r.Component:
        """
        Creates a Component object from a dictionary of component data.

        Parameters
        ----------
        component_data : dict
            A dictionary containing component metadata.

        Returns
        -------
        Component
            A Component object (Plot, DataFrame, or Markdown) populated with the
            provided metadata.
        """
        try:
            return self._dispatch_component_creation(component_data)
        except KeyError as e:
            missing_key = e.args[0] if e.args else "unknown"
            component_title = component_data.get("title", "<no title>")
            raise ValueError(
                f"Component '{component_title}' in the report config is missing "
                f"the required key '{missing_key}' "
                f"(component type: {component_data.get('component_type')})."
            ) from e

    def _dispatch_component_creation(self, component_data: dict) -> r.Component:
        """
        Creates the component object matching the type given in the component data.

        Parameters
        ----------
        component_data : dict
            A dictionary containing component metadata.

        Returns
        -------
        Component
            A Component object populated with the provided metadata.

        Raises
        ------
        KeyError
            If a required key is missing from the component data.
        """
        # Determine the component type
        component_type = assert_enum_value(
            r.ComponentType, component_data["component_type"], self.logger
        )

        # Dispatch to the corresponding creation method
        if component_type == r.ComponentType.PLOT:
            return self._create_plot_component(component_data)
        elif component_type == r.ComponentType.DATAFRAME:
            return self._create_dataframe_component(component_data)
        elif component_type == r.ComponentType.MARKDOWN:
            return self._create_markdown_component(component_data)
        elif component_type == r.ComponentType.HTML:
            return self._create_html_component(component_data)
        elif component_type == r.ComponentType.APICALL:
            return self._create_apicall_component(component_data)
        elif component_type == r.ComponentType.CHATBOT:
            return self._create_chatbot_component(component_data)

    def _create_plot_component(self, component_data: dict) -> r.Plot:
        """
        Creates a Plot component.

        Parameters
        ----------
        component_data : dict
            A dictionary containing plot component metadata.

        Returns
        -------
        Plot
            A Plot object populated with the provided metadata.
        """
        # Validate enum fields
        plot_type = assert_enum_value(
            r.PlotType, component_data["plot_type"], self.logger
        )
        csv_network_format = (
            assert_enum_value(
                r.CSVNetworkFormat,
                component_data.get("csv_network_format", ""),
                self.logger,
            )
            if component_data.get("csv_network_format")
            else None
        )

        return r.Plot(
            title=component_data["title"],
            logger=self.logger,
            file_path=component_data["file_path"],
            plot_type=plot_type,
            csv_network_format=csv_network_format,
            caption=component_data.get("caption"),
        )

    def _create_dataframe_component(self, component_data: dict) -> r.DataFrame:
        """
        Creates a DataFrame component.

        Parameters
        ----------
        component_data : dict
            A dictionary containing dataframe component metadata.

        Returns
        -------
        DataFrame
            A DataFrame object populated with the provided metadata.
        """
        # Validate enum field and return dataframe
        file_format = assert_enum_value(
            r.DataFrameFormat, component_data["file_format"], self.logger
        )

        return r.DataFrame(
            title=component_data["title"],
            logger=self.logger,
            file_path=component_data["file_path"],
            file_format=file_format,
            delimiter=component_data.get("delimiter"),
            caption=component_data.get("caption"),
        )

    def _create_markdown_component(self, component_data: dict) -> r.Markdown:
        """
        Creates a Markdown component.

        Parameters
        ----------
        component_data : dict
            A dictionary containing markdown component metadata.

        Returns
        -------
        Markdown
            A Markdown object populated with the provided metadata.
        """
        return r.Markdown(
            title=component_data["title"],
            logger=self.logger,
            file_path=component_data["file_path"],
            caption=component_data.get("caption"),
        )

    def _create_html_component(self, component_data: dict) -> r.Html:
        """
        Creates an Html component.

        Parameters
        ----------
        component_data : dict
            A dictionary containing hml component metadata.

        Returns
        -------
        Html
            An Html object populated with the provided metadata.
        """
        return r.Html(
            title=component_data["title"],
            logger=self.logger,
            file_path=component_data["file_path"],
            caption=component_data.get("caption"),
        )

    def _create_apicall_component(self, component_data: dict) -> r.APICall:
        """
        Creates an APICall component.

        Parameters
        ----------
        component_data : dict
            A dictionary containing apicall component metadata.

        Returns
        -------
        APICall
            An APICall object populated with the provided metadata.
        """
        request_body = component_data.get("request_body")
        parsed_body = None
        if request_body:
            try:
                parsed_body = json.loads(request_body)
            except json.JSONDecodeError as e:
                self.logger.exception("Failed to parse request_body JSON")
                raise ValueError(
                    f"Invalid JSON in request_body of API call "
                    f"'{component_data.get('title')}' "
                    f"(line {e.lineno}, column {e.colno}): {e.msg}."
                ) from e

        return r.APICall(
            title=component_data["title"],
            logger=self.logger,
            api_url=component_data["api_url"],
            method=component_data["method"],
            caption=component_data.get("caption"),
            headers=component_data.get("headers"),
            params=component_data.get("params"),
            request_body=parsed_body,
        )

    def _create_chatbot_component(self, component_data: dict) -> r.ChatBot:
        """
        Creates a ChatBot component.

        Parameters
        ----------
        component_data : dict
            A dictionary containing apicall component metadata.

        Returns
        -------
        APICall
            A chatbot object populated with the provided metadata.
        """
        return r.ChatBot(
            title=component_data["title"],
            logger=self.logger,
            api_url=component_data["api_url"],
            model=component_data.get("model"),
            caption=component_data.get("caption"),
            headers=component_data.get("headers"),
            params=component_data.get("params"),
        )
