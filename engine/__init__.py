__all__ = ['process_dataframe', 'generate_report', 'validate_report']


def __getattr__(name):
    if name == 'process_dataframe':
        from .stage1_stats import process_dataframe
        return process_dataframe
    if name == 'generate_report':
        from .stage2_narration import generate_report
        return generate_report
    if name == 'validate_report':
        from .stage3_validation import validate_report
        return validate_report
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
