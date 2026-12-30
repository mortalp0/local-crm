"""Compatibility entry point for CRM local.

Implementation lives in the crm package; this module keeps `streamlit run app.py`
and existing imports working.
"""
from crm.config import *
from crm.core import *
from crm.ui.common import *
from crm.ui.views import *
from crm.imports import *
from crm.admin import *
from crm.main import main

if __name__ == "__main__":
    main()
