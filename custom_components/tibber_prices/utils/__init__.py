"""
Helpers shared by the service actions and the entities.

The pure price computation lives in logic/. What stays here reads the coordinator data or needs
the home timezone, and sits below both the service actions and the entities that share it:
chart_data.py builds the get_chartdata response from a coordinator,
chart_formatters.py formats its intervals and periods with translated labels,
entity_resolver.py reads entity states to resolve a parameter given as an entity reference, and
translations.py loads and reads the integration's translated strings.

For entity-specific utilities (icons, colors, attributes), see entity_utils/ package.
"""
