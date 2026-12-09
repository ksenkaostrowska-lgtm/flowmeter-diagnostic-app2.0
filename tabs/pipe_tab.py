"""
tabs/pipe_tab.py - Zakładka Rurociąg (Arkusz R), bez symulatora.
"""
from tabs.param_tab import ParamTab


class PipeTab(ParamTab):
    CONFIG = "config_pipe.json"
    TITLE = "Rurociąg (Arkusz R)"