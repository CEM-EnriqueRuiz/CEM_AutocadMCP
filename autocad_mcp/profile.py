"""AutoCAD's profile for the shared service core (cem_mcp_service, CEMENGAL/CEM_Workspace#68, #72).

The service, its guard, the identity, the relay, the bridge and the instance supervisor are the core's, which names no
software: every name and number that is AutoCAD's is here. `/autocad/*` is this repo's alone."""
from cem_mcp_service.profile import SoftwareProfile

# Cemengal: opening the connector is pressing it, and only a press opens the sign-in window (CEMENGAL/CEM_Workspace#76).
# Civil 3D 2027 has no button of this one: there, the shortcut.
_PRESS = "press CEM_AutocadMCP (Cemengal tab, CEM_AI panel; or open it from the Start menu) and sign in"

AUTOCAD = SoftwareProfile(
    key="autocad",
    path_prefix="/autocad",  # /autocad/mcp and /autocad/connect
    default_port=7449,
    server_name="cem-autocadmcp",
    session_header="X-Cem-Autocad-Session",
    vpn_only_code="autocadmcp_vpn_only",
    sessions_tool="autocad_sessions",
    use_session_tool="autocad_use_session",
    sessions_tool_description=(
        "CEMENGAL TOOL (AutocadMCP sessions, read-only): the AutoCADs (or Civil 3Ds) your connector has joined to the "
        "AutocadMCP service, one per AutoCAD process: id, machine, process id, active drawing, and which one this "
        "connection is bound to. With several, bind one with autocad_use_session before any other call. The drawing "
        "says so when another AutoCAD is open on that computer and cannot be reached."
    ),
    use_session_tool_description=(
        "CEMENGAL TOOL (AutocadMCP sessions, read-only): bind this connection to one of your connected AutoCADs (an id "
        "from autocad_sessions): every later AutoCAD call goes to it, and fails if that AutoCAD closes (never another "
        "one). Needed when you have several AutoCADs connected."
    ),
    url_env="CEM_AUTOCADMCP_HUB_URL",
    session_env="CEM_AUTOCADMCP_SESSION",
    default_url="https://vpn.cemengal.app/autocad/mcp",
    user_folder=("Cemengal", "AutocadMCP"),
    logger="autocad_mcp",
    app="AutoCAD",
    apps="AutoCADs",
    an_app="an AutoCAD",
    log_noun="autocad",
    button="CEM_AutocadMCP",
    sign_in=f"on the computer with AutoCAD, {_PRESS}",
    sign_in_again=f"on that computer, {_PRESS}",
    service_label="AutocadMCP",
    mcp_label="AutoCAD MCP",
    max_sessions=8,
    call_timeout=60,  # the hosts' own limit per call (docs/decisions/0005); the tools stop at 40 s
    hold_after_timeout=True,  # a call that outlives it is still running in AutoCAD
    concurrent_calls=1,  # AutoCAD does one thing at a time, and the supervisor needs it
    max_message_bytes=16 * 1024 * 1024,
)
