def test_imports():
    import vuegen
    import vuegen.__main__
    import vuegen.plot_utils
    import vuegen.quarto_reportview
    import vuegen.report
    import vuegen.report_generator
    import vuegen.streamlit_reportview
    import vuegen.utils

    assert vuegen.__version__


# The documentation notebooks call only functions that report_generator exports
def test_report_generator_exports_the_functions_the_notebooks_call():
    # Given the report_generator module
    import vuegen.report_generator

    # When its public names are read
    public_names = vuegen.report_generator.__all__

    # Then both functions the notebooks call are among them
    assert "get_report" in public_names
    assert "load_yaml_config" in public_names
