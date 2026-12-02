"""
tabs/viscosity_tab.py - Zakładka Lepkość (Arkusz T): Temp. min + tabela 40 wartości.
"""
from tabs.param_tab import ParamTab


class ViscosityTab(ParamTab):
    CONFIG = "config_viscosity.json"
    TITLE = "Lepkość (Arkusz T)"