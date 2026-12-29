"""The API that apps use, in one namespace: ``import composeui as cui``, then ``cui.FormView``.

Each name is also in its module of `composeui.core`, which the API reference follows.
"""

from __future__ import annotations

from importlib.metadata import version

import composeui.core.application as _application
import composeui.core.chartimage as _chartimage
import composeui.core.client as _client
import composeui.core.colorscale as _colorscale
import composeui.core.dashboard as _dashboard
import composeui.core.dataframesource as _dataframesource
import composeui.core.geojson as _geojson
import composeui.core.hexagons as _hexagons
import composeui.core.histogram as _histogram
import composeui.core.jobs as _jobs
import composeui.core.model as _model
import composeui.core.qtstyle as _qtstyle
import composeui.core.reactivity as _reactivity
import composeui.core.services as _services
import composeui.core.shared as _shared
import composeui.core.signal as _signal
import composeui.core.sqlitemodel as _sqlitemodel
import composeui.core.study as _study
import composeui.core.theme as _theme
import composeui.core.translation as _translation
import composeui.core.view as _view
import composeui.core.webstyle as _webstyle
import composeui.core.webwidget as _webwidget
from composeui.core.application import *
from composeui.core.application import LOGGER
from composeui.core.chartimage import *
from composeui.core.client import *
from composeui.core.colorscale import *
from composeui.core.dashboard import *
from composeui.core.dataframesource import *
from composeui.core.geojson import *
from composeui.core.hexagons import *
from composeui.core.histogram import *
from composeui.core.jobs import *
from composeui.core.model import *
from composeui.core.qtstyle import *
from composeui.core.reactivity import *
from composeui.core.registry import RendererType
from composeui.core.services import *
from composeui.core.shared import *
from composeui.core.signal import *
from composeui.core.signal import LOGGER as SIGNAL_LOGGER
from composeui.core.sqlitemodel import *
from composeui.core.study import *
from composeui.core.theme import *
from composeui.core.translation import *
from composeui.core.view import *
from composeui.core.webstyle import *
from composeui.core.webwidget import *

__all__ = ["LOGGER", "SIGNAL_LOGGER", "RendererType", "__version__"]
__all__ += _application.__all__
__all__ += _chartimage.__all__
__all__ += _client.__all__
__all__ += _colorscale.__all__
__all__ += _dashboard.__all__
__all__ += _dataframesource.__all__
__all__ += _geojson.__all__
__all__ += _hexagons.__all__
__all__ += _histogram.__all__
__all__ += _jobs.__all__
__all__ += _model.__all__
__all__ += _qtstyle.__all__
__all__ += _reactivity.__all__
__all__ += _services.__all__
__all__ += _shared.__all__
__all__ += _signal.__all__
__all__ += _sqlitemodel.__all__
__all__ += _study.__all__
__all__ += _theme.__all__
__all__ += _translation.__all__
__all__ += _view.__all__
__all__ += _webstyle.__all__
__all__ += _webwidget.__all__

#: the version of the installed package, from its tag (setuptools-scm)
__version__ = version("composeui")
