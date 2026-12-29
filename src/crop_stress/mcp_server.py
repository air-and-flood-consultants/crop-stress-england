"""An MCP server, so an AI assistant can ask the same three questions: crop-stress-mcp"""

from __future__ import annotations

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ModuleNotFoundError as e:
    raise SystemExit('The MCP server needs one more package. Run: python -m pip install "crop-stress-england[mcp] @ git+https://github.com/air-and-flood-consultants/crop-stress-england"') from e

from . import __version__, tool

server = MCPServer(
    "crop-stress-england",
    version=__version__,
    instructions="How green England's arable fields are against every other year since 2000, from open satellite pictures. The pictures "
    "do not say why fields are brown: wet winters and dry springs have both done it. Say so. One of the two satellites, Terra, stopped on 1 December 2026, so from 2027 there is a new "
    "picture every 16 days, not every 8: pass on 'fewer_pictures', and 'without_terra' where an answer has it. Always pass on how good a harvest forecast is in that region, and 'from_2027_with_aqua_alone' where an answer has it: that is the record to expect from 2027. Never guess a postcode.",
)


def _ask(question, *args) -> dict:
    """Pass the reason on, so the assistant can put it right instead of guessing."""
    try:
        return question(*args)
    except tool.NotFound as e:
        raise ToolError(str(e)) from e


@server.tool()
def field_greenness(where: str, date: str | None = None) -> dict:
    """How green the arable fields are at an English postcode, 'latitude longitude', county or region, against the same dates in other years. Date like 2026-06-15."""
    return _ask(tool.fields, where, date)


@server.tool()
def brownest_counties(date: str | None = None, top: int = 10) -> dict:
    """The English counties where the most arable land is browner than in nine years out of ten on a date."""
    return _ask(tool.brownest, date, top)


@server.tool()
def harvest_forecast(region: str, crop: str = "wheat", known_by: str = "1 July", year: int | None = None) -> dict:
    """Forecast yield of wheat or oilseed rape in an English region from what was known by 1 June or 1 July (oilseed rape also 1 May), with a range and how good it is."""
    return _ask(tool.harvest, region, crop, known_by, year)


def main():
    server.run()


if __name__ == "__main__":
    main()
