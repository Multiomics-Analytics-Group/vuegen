"""Exceptions raised by library code name what failed, where, and what to do."""

import io
import logging
from unittest import mock

import pytest
import requests

from vuegen import report as r
from vuegen import table_utils
from vuegen.config_manager import ConfigManager
from vuegen.report_generator import get_report
from vuegen.utils import (
    cyjs_to_networkx,
    load_yaml_config,
    pyvishtml_to_networkx,
    write_yaml_config,
)


class TestGetSheetNames:
    def test_missing_excel_engine_names_file_and_engine(self):
        # Given an Excel read that fails because the engine is not installed
        with mock.patch.object(
            table_utils.pd, "ExcelFile", side_effect=ImportError("no openpyxl")
        ):
            # When the sheet names are requested
            with pytest.raises(ImportError) as error_info:
                table_utils.get_sheet_names("data/book.xlsx")

        # Then the message names the file and the engine to install
        assert "data/book.xlsx" in str(error_info.value)
        assert "openpyxl" in str(error_info.value)
        assert isinstance(error_info.value.__cause__, ImportError)

    def test_invalid_workbook_names_file(self):
        # Given a file pandas cannot read as an Excel workbook
        with mock.patch.object(
            table_utils.pd, "ExcelFile", side_effect=ValueError("bad format")
        ):
            # When the sheet names are requested
            with pytest.raises(ValueError) as error_info:
                table_utils.get_sheet_names("data/broken.xls")

        # Then the message names the file
        assert "data/broken.xls" in str(error_info.value)


class TestLoadYamlConfig:
    def test_invalid_yaml_names_file_and_line(self, tmp_path):
        # Given a YAML file with a syntax error on line 2
        config_file = tmp_path / "config.yaml"
        config_file.write_text("report:\n  title: [unclosed\n")

        # When it is loaded
        with pytest.raises(ValueError) as error_info:
            load_yaml_config(config_file)

        # Then the message names the file and a line
        assert str(config_file) in str(error_info.value)
        assert "line" in str(error_info.value)

    def test_unreadable_file_names_file(self, tmp_path):
        # Given a path that exists but cannot be opened as a file
        directory_as_config = tmp_path / "config.yaml"
        directory_as_config.mkdir()

        # When it is loaded
        with pytest.raises(OSError) as error_info:
            load_yaml_config(directory_as_config)

        # Then the message names the path
        assert str(directory_as_config) in str(error_info.value)


class TestWriteYamlConfig:
    def test_missing_title_is_named(self, tmp_path):
        # Given YAML data without a report title
        yaml_data = {"report": {}}

        # When it is written
        with pytest.raises(ValueError) as error_info:
            write_yaml_config(yaml_data, tmp_path)

        # Then the message names the missing entry
        assert "'report' -> 'title'" in str(error_info.value)

    def test_unwritable_directory_names_target_file(self, tmp_path):
        # Given a directory where opening the output file fails
        yaml_data = {"report": {"title": "My Report"}}
        with mock.patch("builtins.open", side_effect=PermissionError("denied")):
            # When the config is written
            with pytest.raises(OSError) as error_info:
                write_yaml_config(yaml_data, tmp_path)

        # Then the message names the target file
        assert "my_report_config.yaml" in str(error_info.value)


class TestNetworkReaders:
    def test_cyjs_missing_key_names_key_and_file(self, tmp_path):
        # Given a .cyjs file without the 'elements' key
        cyjs_file = tmp_path / "network.cyjs"
        cyjs_file.write_text("{}")

        # When it is converted
        with pytest.raises(ValueError) as error_info:
            cyjs_to_networkx(str(cyjs_file))

        # Then the message names the key and the file
        assert "'elements'" in str(error_info.value)
        assert str(cyjs_file) in str(error_info.value)

    def test_cyjs_invalid_json_names_file(self, tmp_path):
        # Given a .cyjs file that is not valid JSON
        cyjs_file = tmp_path / "network.cyjs"
        cyjs_file.write_text("{not json")

        # When it is converted
        with pytest.raises(ValueError) as error_info:
            cyjs_to_networkx(str(cyjs_file))

        # Then the message names the file
        assert str(cyjs_file) in str(error_info.value)

    def test_pyvis_html_without_network_data_names_file(self, tmp_path):
        # Given an HTML file that has no Pyvis network data
        html_file = tmp_path / "page.html"
        html_file.write_text("<html><body><p>hi</p></body></html>")

        # When it is converted
        with pytest.raises(ValueError) as error_info:
            pyvishtml_to_networkx(str(html_file))

        # Then the message names the file
        assert str(html_file) in str(error_info.value)

    def test_pyvis_html_missing_file_names_file(self, tmp_path):
        # Given a path that does not exist
        html_file = tmp_path / "missing.html"

        # When it is converted
        with pytest.raises(OSError) as error_info:
            pyvishtml_to_networkx(str(html_file))

        # Then the message names the file
        assert str(html_file) in str(error_info.value)

    def test_network_read_failure_names_file(self, tmp_path):
        # Given a network file with an invalid CSV edge list
        network_file = tmp_path / "edgelist.csv"
        network_file.write_text("a,b\n1,2\n")
        network = r.Plot(
            title="Net",
            logger=logging.getLogger("test"),
            file_path=str(network_file),
            plot_type=r.PlotType.INTERACTIVE_NETWORK,
            csv_network_format=r.CSVNetworkFormat.EDGELIST,
        )

        # When the network is read
        with pytest.raises(RuntimeError) as error_info:
            network.read_network()

        # Then the message names the file and the missing columns
        assert str(network_file) in str(error_info.value)
        assert "source" in str(error_info.value)


class TestConfigManager:
    def test_unparsable_json_warning_includes_reason(self, tmp_path, caplog):
        # Given a .json file that is not valid JSON
        json_file = tmp_path / "plot.json"
        json_file.write_text("{not json")

        # When its component config is created
        with caplog.at_level(logging.WARNING):
            ConfigManager()._create_component_config_fromfile(json_file)

        # Then the warning names the file and the parse problem
        assert str(json_file) in caplog.text
        assert "JSONDecodeError" in caplog.text

    def test_component_missing_key_names_key_and_component(self):
        # Given a markdown component without a file_path
        component_data = {"component_type": "markdown", "title": "My Notes"}

        # When the component is created
        with pytest.raises(ValueError) as error_info:
            ConfigManager()._create_component(component_data)

        # Then the message names the component and the missing key
        assert "My Notes" in str(error_info.value)
        assert "'file_path'" in str(error_info.value)

    def test_report_without_title_is_named(self):
        # Given a config without a report title
        config = {"report": {}}

        # When the report is initialized
        with pytest.raises(ValueError) as error_info:
            ConfigManager().initialize_report(config)

        # Then the message names the missing entry
        assert "'report' -> 'title'" in str(error_info.value)

    def test_section_without_title_is_named(self):
        # Given a section without a title
        config = {"report": {"title": "R"}, "sections": [{"components": []}]}

        # When the report is initialized
        with pytest.raises(ValueError) as error_info:
            ConfigManager().initialize_report(config)

        # Then the message names the missing key
        assert "'title'" in str(error_info.value)

    def test_invalid_request_body_names_api_call(self):
        # Given an API call component with a malformed request body
        component_data = {
            "component_type": "apicall",
            "title": "Search",
            "api_url": "https://example.test",
            "method": "POST",
            "request_body": "{bad",
        }

        # When the component is created
        with pytest.raises(ValueError) as error_info:
            ConfigManager()._create_component(component_data)

        # Then the message names the API call
        assert "Search" in str(error_info.value)


class TestAPICall:
    def test_failed_request_logs_url_method_and_status(self, caplog):
        # Given an API call whose server answers with an HTTP error
        failed_response = mock.Mock(status_code=503)
        http_error = requests.exceptions.HTTPError("503", response=failed_response)
        api_call = r.APICall(
            title="Status",
            logger=logging.getLogger("test_api"),
            api_url="https://example.test/api",
            method="get",
        )

        # When the request is made (the network is mocked)
        with mock.patch.object(r.requests, "request", side_effect=http_error):
            with caplog.at_level(logging.ERROR):
                result = api_call.make_api_request()

        # Then None is returned and the log names URL, method and status
        assert result is None
        assert "https://example.test/api" in caplog.text
        assert "GET" in caplog.text
        assert "503" in caplog.text


class TestGetReport:
    def test_invalid_config_names_config_file(self, tmp_path):
        # Given a config file whose report has no title
        config_file = tmp_path / "config.yaml"
        config_file.write_text("report:\n  description: no title\n")

        # When a report is requested from it
        with pytest.raises(ValueError) as error_info:
            get_report(
                report_type="streamlit",
                logger=logging.getLogger("test_get_report"),
                config_path=config_file,
                output_dir=tmp_path / "out",
            )

        # Then the message names the config file
        assert str(config_file) in str(error_info.value)
