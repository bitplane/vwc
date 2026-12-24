# Starts coverage in every Python process the integration tests run, when
# COVERAGE_PROCESS_START is set. The tests put this directory on PYTHONPATH.
try:
    import coverage

    coverage.process_startup()
except ImportError:
    pass
