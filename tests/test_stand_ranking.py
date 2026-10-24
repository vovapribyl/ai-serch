import pytest

from product_search.search.stand_contracts import Selection, StandError
from product_search.search.stand_ranking import rank
from tests.helpers.stand_fixtures import photo, product


def test_two_formulas_share_assignment_and_use_different_denominators():
    results = rank(photo(2), (product(9),))
    assert len(results) == 7
    assert len(results) == 7
    for result in results:
        assert result.rankings[0].formula == "all_query_regions"
        assert result.rankings[0].items[0].score == 0.5
        assert result.rankings[1].formula == "assigned_pairs"
        assert result.rankings[1].items[0].score == 1.0
        assert result.matches[0].pairs[0][:2] == (1, 1)
        assert result.matches[0].unmatched_query == (2,)


@pytest.mark.parametrize("count", [18, 542])
def test_full_order_is_not_cut_to_ten_and_ties_keep_original_ids(count):
    results = rank(photo(1), tuple(product(i) for i in reversed(range(1, count + 1))))
    assert len(results) == 7
    for result in results:
        for ranking in result.rankings:
            assert [x.product_id for x in ranking.items] == list(range(1, count + 1))
            assert [x.rank for x in ranking.items] == list(range(1, count + 1))


def test_sparse_selection_preserves_original_ordinals_and_excluded_photo():
    selection = Selection((3,), (("1", (4,)), ("2", ())))
    results = rank(photo(3), (product(1, 4), product(2)), selection)
    assert len(results) == 7
    for result in results:
        assert result.matches[0].pairs[0][:2] == (3, 4)
        assert result.matches[0].excluded_query == (1, 2)
        assert result.matches[0].excluded_candidate == (1, 2, 3)
        assert result.matches[1].status == "EXCLUDED"
        assert result.matches[1].scores == (None, None)
        assert len(result.rankings[0].items) == 1


def test_small_complete_catalog_is_not_a_partial_order():
    results = rank(photo(1), ())
    assert len(results) == 7
    for r in results:
        assert len(r.rankings) == 2
        assert r.rankings[0].items == ()


@pytest.mark.parametrize("limit", [0, True, 16385])
def test_solver_limit_cannot_expand_existing_ceiling(limit):
    with pytest.raises(StandError):
        rank(photo(1), (product(1),), max_states=limit)


def test_catalog_vectors_are_not_retained_across_all_partitions():
    import weakref

    first_ref = None

    def products():
        nonlocal first_ref
        first = product(1)
        first_ref = weakref.ref(first)
        yield first
        del first
        yield product(2)
        assert first_ref() is None, "rank retained old catalog vectors"
        yield product(3)

    assert len(rank(photo(1), products())) == 7
