"""Advanced cache invalidation strategies for hass-mcp.

This module provides sophisticated cache invalidation strategies including:
- Hierarchical invalidation (parent invalidates children)
- Dependency-based invalidation
- Invalidation chains
- Template-based pattern generation
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)


class InvalidationStrategy:
    """Advanced invalidation strategies for cache management."""

    # Cache keys are "{prefix}:{function}:{arguments}", for example
    # "automations:get_automation_config:automation_id=morning" or
    # "entities:state:entities:get_entity_state:entity_id=light.kitchen:...".
    # A pattern such as "automations:*" therefore already covers everything cached
    # under its prefix. This table adds what lives under ANOTHER prefix and is built
    # from the same data: clearing the pattern on the left also clears those on the right.
    HIERARCHY = {
        "registry": {
            # Devices and the entities of an area are read from the registries.
            "registry:*": ["devices:*", "areas:*"],
        },
        "areas": {
            # Devices carry the area they are in.
            "areas:*": ["devices:*"],
        },
        "integrations": {
            # Removing or disabling an integration removes its devices and entities.
            "integrations:*": ["devices:*", "registry:*", "entities:*"],
        },
    }

    # Named groups of patterns for common writes. Use with @invalidate_cache(chain=...).
    INVALIDATION_CHAINS = {
        # A state changed: single states, lists and domain summaries all carry states.
        "entity_update": ["entities:*", "areas:get_area_entities:*"],
        "entity_action": ["entities:*", "areas:get_area_entities:*"],
        "automation_update": ["automations:*"],
        "automation_create": ["automations:*"],
        "automation_delete": ["automations:*"],
        "area_update": ["areas:*"],
        "scene_create": ["scenes:*"],
        "scene_update": ["scenes:*"],
        "device_update": ["devices:*", "registry:*"],
        "blueprint_import": ["blueprints:*"],
    }

    @classmethod
    def expand_pattern(cls, pattern: str, visited: set[str] | None = None) -> list[str]:
        """
        Expand a pattern to include hierarchical children.

        Args:
            pattern: Base pattern to expand
            visited: Set of already visited patterns to prevent infinite recursion

        Returns:
            List of patterns including parent and all children
        """
        if visited is None:
            visited = set()

        # Prevent infinite recursion
        if pattern in visited:
            return [pattern]

        visited.add(pattern)
        patterns = [pattern]

        for hierarchy in cls.HIERARCHY.values():
            for child in hierarchy.get(pattern, []):
                if child not in visited:
                    patterns.extend(cls.expand_pattern(child, visited))

        # Remove duplicates while preserving order
        seen = set()
        unique_patterns = []
        for p in patterns:
            if p not in seen:
                seen.add(p)
                unique_patterns.append(p)

        return unique_patterns

    @classmethod
    def _pattern_matches(cls, pattern: str, parent_pattern: str) -> bool:
        """
        Check if a pattern matches a parent pattern.

        Args:
            pattern: Pattern to check
            parent_pattern: Parent pattern to match against

        Returns:
            True if pattern matches parent pattern
        """
        # Convert wildcard pattern to regex
        regex_pattern = parent_pattern.replace("*", ".*")
        return bool(re.match(f"^{regex_pattern}$", pattern))

    @classmethod
    def get_invalidation_chain(cls, chain_name: str, **kwargs) -> list[str]:
        """
        Get invalidation chain patterns with template substitution.

        Args:
            chain_name: Name of the invalidation chain
            **kwargs: Template variables for pattern substitution

        Returns:
            List of patterns to invalidate

        Raises:
            ValueError: If chain_name is not found
        """
        if chain_name not in cls.INVALIDATION_CHAINS:
            raise ValueError(f"Invalidation chain '{chain_name}' not found")

        chain = cls.INVALIDATION_CHAINS[chain_name]
        patterns = []

        for pattern_template in chain:
            # Substitute template variables
            try:
                pattern = pattern_template.format(**kwargs)
                patterns.append(pattern)
            except KeyError as e:
                logger.warning(
                    f"Missing template variable {e} for pattern '{pattern_template}' in chain '{chain_name}'"
                )
                # Include original pattern if substitution fails
                patterns.append(pattern_template)

        return patterns

    @classmethod
    def resolve_pattern_template(cls, pattern: str, **kwargs) -> str:
        """
        Resolve a pattern template with variables.

        Args:
            pattern: Pattern template with {variable} placeholders
            **kwargs: Variables for substitution

        Returns:
            Resolved pattern string

        Examples:
            >>> resolve_pattern_template("entities:state:*entity_id={entity_id}:*", entity_id="light.kitchen")
            "entities:state:*entity_id=light.kitchen:*"
        """
        try:
            return pattern.format(**kwargs)
        except KeyError as e:
            logger.warning(f"Missing template variable {e} for pattern '{pattern}'")
            return pattern

    @classmethod
    def extract_entity_id_from_key(cls, cache_key: str) -> str | None:
        """
        Extract entity_id from a cache key if present.

        Args:
            cache_key: Cache key to parse

        Returns:
            Entity ID if found, None otherwise

        Examples:
            >>> extract_entity_id_from_key("entities:state:entities:get_entity_state:entity_id=light.living_room:fields=None")
            "light.living_room"
        """
        # Try to extract entity_id from common patterns
        patterns = [r"entity_id=([^:]+)"]

        for pattern in patterns:
            match = re.search(pattern, cache_key)
            if match:
                return match.group(1)

        return None

    @classmethod
    def extract_domain_from_key(cls, cache_key: str) -> str | None:
        """
        Extract domain from a cache key if present.

        Args:
            cache_key: Cache key to parse

        Returns:
            Domain if found, None otherwise

        Examples:
            >>> extract_domain_from_key("entities:get_entities:domain=light:limit=100")
            "light"
        """
        # Try to extract domain from common patterns
        patterns = [r"(?:^|:)domain=([^:]+)"]

        for pattern in patterns:
            match = re.search(pattern, cache_key)
            if match:
                return match.group(1)

        # Try to extract from entity_id
        entity_id = cls.extract_entity_id_from_key(cache_key)
        if entity_id:
            parts = entity_id.split(".")
            if len(parts) > 0:
                return parts[0]

        return None

    @classmethod
    def build_dependency_patterns(cls, cache_key: str) -> list[str]:
        """
        Build dependency patterns for a cache key.

        When a cache entry is created, this method determines what other
        cache entries might depend on it and should be invalidated when
        this entry changes.

        Args:
            cache_key: Cache key to analyze

        Returns:
            List of patterns that should be invalidated when this key changes
        """
        prefix = cache_key.split(":", 1)[0]
        patterns = [f"{prefix}:*"] if prefix else []
        for extra in cls.expand_pattern(f"{prefix}:*")[1:]:
            if extra not in patterns:
                patterns.append(extra)
        return patterns
