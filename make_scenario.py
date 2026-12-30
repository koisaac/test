"""Compatibility entry point for existing scenario commands and imports."""

if __name__ == "__main__":
    import sys
    from experiment.__main__ import main

    sys.argv.insert(1, "scenario")
    main()
else:
    from experiment.scenario import create_scenarios, load_study_materials, main, resolve_materials
