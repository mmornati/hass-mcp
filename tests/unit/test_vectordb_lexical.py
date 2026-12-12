"""Unit tests for the word search (app.core.vectordb.lexical)."""

import pytest

from app.core.vectordb.lexical import (
    LexicalIndex,
    concepts_for,
    concepts_of,
    describe_entity,
    fold,
    query_terms,
    tokenize,
)
from tests.home_fixture import make_home


def top(query: str, limit: int = 3, **kwargs) -> list[str]:
    return [
        h.entity.entity_id for h in LexicalIndex(make_home()).search(query, limit=limit, **kwargs)
    ]


class TestText:
    def test_fold_removes_accents_and_case(self):
        assert fold("Lumière ÉTAGE") == "lumiere etage"

    def test_tokenize_splits_technical_names(self):
        assert {"salle", "bain", "etage", "04"} <= set(tokenize("salle_bain_etage_04"))

    def test_plural_and_singular_meet(self):
        assert query_terms("lumières") == query_terms("lumiere")
        assert query_terms("lights") == query_terms("light")

    def test_stopwords_are_dropped(self):
        assert query_terms("allume la lumière de la cuisine") == ["lumiere", "cuisine"]
        assert query_terms("où est-ce qu'il fait froid") == ["froid"]

    def test_compound_expressions_become_one_term(self):
        assert query_terms("living room") == ["livingroom"]
        assert query_terms("lave-linge") == query_terms("lave linge") == ["lavelinge"]

    @pytest.mark.parametrize(
        ("word", "concept"),
        [
            ("lumiere", "light"),
            ("lampe", "light"),
            ("luce", "light"),
            ("volet", "cover"),
            ("chauffage", "climate"),
            ("temperatura", "temperature"),
            ("prise", "plug"),
            ("plug", "plug"),
        ],
    )
    def test_words_of_three_languages_name_the_same_concept(self, word, concept):
        assert concept in concepts_for(word)


class TestSearch:
    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            ("lumière du salon", "light.salon_spot_01"),
            ("living room lights", "light.salon_spot_01"),
            ("luci soggiorno", "light.salon_spot_01"),
            ("prises cuisine", "switch.plug_cuisine_01"),
            ("kitchen plugs", "switch.plug_cuisine_01"),
            ("température salle de bain étage", "sensor.radiateur_temperature"),
            ("upstairs bathroom temperature", "sensor.radiateur_temperature"),
            ("volet chambre gaia", "cover.velux_gaia"),
            ("caméra jardin", "camera.reolink_jardin"),
            ("consommation lave-linge", "sensor.lave_linge_power"),
            ("washing machine power", "sensor.lave_linge_power"),
            ("il y a quelqu'un dans le salon", "binary_sensor.capteur_salon_motion"),
            ("chauffage salle de bain", "climate.radiateur"),
            ("allume la lumière de la cuisine", "light.cuisine_01"),
        ],
    )
    def test_finds_what_the_words_designate(self, query, expected):
        assert top(query, limit=1) == [expected]

    def test_area_inherited_from_the_device_is_searchable(self):
        # Nothing in the name or ID of this sensor says "rez-de-chaussée".
        assert "sensor.capteur_salon_temperature" in top("température rez-de-chaussée")

    def test_the_real_thing_ranks_above_an_automation_that_mentions_it(self):
        found = top("lumière salon", limit=5)
        assert found.index("light.salon_spot_01") < found.index("automation.lumieres_salon_soir")

    def test_diagnostic_entities_rank_below_main_ones(self):
        hits = LexicalIndex(make_home()).search("capteur salon", limit=5)
        scores = {h.entity.entity_id: h.score for h in hits}
        assert scores["sensor.capteur_salon_temperature"] > scores["sensor.capteur_salon_battery"]

    def test_unknown_words_find_nothing(self):
        assert top("xyzzy") == []

    def test_empty_query_finds_nothing(self):
        assert top("") == []
        assert top("la de du") == []

    def test_hidden_entities_only_on_request(self):
        assert "light.cachee_salon" not in top("lampe salon", limit=10)
        assert "light.cachee_salon" in top("lampe salon", limit=10, include_hidden=True)

    def test_filters(self):
        assert top("temperature", limit=10, area_id="gaia") == [
            "sensor.temperature_sensor_chambre_gaia"
        ]
        assert set(top("temperature", limit=10, floor_id="etage")) >= {
            "sensor.temperature_sensor_chambre_gaia",
            "sensor.radiateur_temperature",
        }
        assert all(e.startswith("light.") for e in top("salon", limit=10, domain="light"))

    def test_scores_are_between_zero_and_one_and_sorted(self):
        hits = LexicalIndex(make_home()).search("lumière salon", limit=10)
        scores = [h.score for h in hits]
        assert scores == sorted(scores, reverse=True)
        assert all(0.0 < s <= 1.0 for s in scores)

    def test_says_what_matched(self):
        hit = LexicalIndex(make_home()).search("lumière salon", limit=1)[0]
        assert set(hit.matched) == {"lumiere", "salon"}
        assert hit.matched["lumiere"] == "concept"

    def test_one_weak_word_out_of_several_scores_low(self):
        # "watch a movie" shares a few letters with a "watchdog": not an answer.
        graph = make_home()
        graph.entities["sun.sun"].name = "Docker watchdog"
        hits = LexicalIndex(graph).search("watch a movie", limit=5)
        assert all(h.score < 0.1 for h in hits)

    def test_a_much_longer_word_with_the_same_start_is_another_word(self):
        graph = make_home()
        graph.entities["sun.sun"].name = "Temporisation"
        assert LexicalIndex(graph).search("tempo", limit=5) == []


class TestDescribeEntity:
    def test_description_carries_the_context_but_not_the_state(self):
        graph = make_home()
        text = describe_entity(graph.entities["sensor.capteur_salon_temperature"])
        for part in ("Capteur Salon Temperature", "Salon", "Rez-de-chaussée", "temperature"):
            assert part in text
        assert "on" not in text.split()

    def test_description_is_stable(self):
        graph = make_home()
        entity = graph.entities["light.salon_spot_01"]
        assert describe_entity(entity) == describe_entity(make_home().entities[entity.entity_id])


class TestDomainScopedDeviceClasses:
    """``moisture`` means a humidity level on a sensor and a leak on a binary sensor."""

    @staticmethod
    def entity(domain: str, device_class: str | None):
        from dataclasses import replace

        base = next(iter(make_home().entities.values()))
        return replace(
            base, entity_id=f"{domain}.cellar_probe", domain=domain, device_class=device_class
        )

    def test_binary_moisture_is_a_leak_not_humidity(self):
        found = concepts_of(self.entity("binary_sensor", "moisture"))
        assert "leak" in found
        assert "humidity" not in found

    def test_sensor_moisture_is_humidity_not_a_leak(self):
        found = concepts_of(self.entity("sensor", "moisture"))
        assert "humidity" in found
        assert "leak" not in found

    def test_unscoped_classes_still_match_in_any_domain(self):
        assert "humidity" in concepts_of(self.entity("sensor", "humidity"))
        assert "opening" in concepts_of(self.entity("binary_sensor", "window"))

    def test_no_device_class_matches_by_domain_only(self):
        assert concepts_of(self.entity("light", None)) == {"light"}
