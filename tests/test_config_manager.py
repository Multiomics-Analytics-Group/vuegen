import logging

from vuegen.config_manager import ConfigManager


def test_create_title_keeps_dots_in_folder_names():
    cm = ConfigManager()
    # Folder names have no extension, so nothing after a dot may be stripped
    # A dot within the name is kept, it can be part of the name (abbreviation)
    assert cm._create_title("Test._Species", is_dir=True) == "Test. Species"
    assert cm._create_title("1._Species", is_dir=True) == "Species"
    assert cm._create_title("v1.2_results", is_dir=True) == "V1.2 Results"
    # File names still lose their extension
    assert cm._create_title("1_my_table.csv") == "My Table"


def test_create_yamlconfig_fromdir_keeps_dots_in_folder_names(tmp_path):
    base_dir = tmp_path / "My.Report"
    section_dir = base_dir / "1._Test._Species"
    subsection_dir = section_dir / "2._Sub.Section"
    subsection_dir.mkdir(parents=True)
    (subsection_dir / "1_my_table.csv").write_text("a,b\n1,2\n")

    config, _ = ConfigManager().create_yamlconfig_fromdir(str(base_dir))

    assert config["report"]["title"] == "My.Report"
    (section,) = config["sections"]
    assert section["title"] == "Test. Species"
    (subsection,) = section["subsections"]
    assert subsection["title"] == "Sub.Section"
    assert [c["title"] for c in subsection["components"]] == ["My Table"]


def test_create_yamlconfig_fromdir_skips_unsupported_files(tmp_path, caplog):
    """Files with unknown extensions are logged as errors and left out of the config,
    without failing the config creation."""
    subsection_dir = tmp_path / "report" / "1_section" / "1_sub"
    subsection_dir.mkdir(parents=True)
    (subsection_dir / "1_table.csv").write_text("a,b\n1,2\n")
    (subsection_dir / "2_data.xyz").write_text("unknown")
    (subsection_dir / ".hidden").write_text("unknown")

    with caplog.at_level(logging.ERROR):
        config, _ = ConfigManager().create_yamlconfig_fromdir(str(tmp_path / "report"))

    (section,) = config["sections"]
    (subsection,) = section["subsections"]
    assert [c["title"] for c in subsection["components"]] == ["Table"]
    assert "Unsupported file extension: .xyz" in caplog.text
    assert "Unsupported file extension: .hidden" in caplog.text


def test_create_yamlconfig_fromdir_only_unsupported_files(tmp_path):
    """A folder with only unknown file types gives a subsection without components."""
    subsection_dir = tmp_path / "report" / "1_section" / "1_sub"
    subsection_dir.mkdir(parents=True)
    (subsection_dir / "data.xyz").write_text("unknown")

    config, _ = ConfigManager().create_yamlconfig_fromdir(str(tmp_path / "report"))

    (section,) = config["sections"]
    (subsection,) = section["subsections"]
    assert subsection["components"] == []
