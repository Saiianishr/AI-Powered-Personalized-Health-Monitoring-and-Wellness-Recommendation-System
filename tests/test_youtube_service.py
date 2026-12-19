"""
Unit Tests for YouTube Recipe Discovery Service & Fallback Handling.
"""

from unittest.mock import patch, MagicMock
from app.services.youtube_recipe_service import YouTubeRecipeService


def test_build_recipe_query_with_diet_cuisine_and_lang():
    """Verify dynamic query generation incorporates diet, cuisine, and language tokens."""
    q_tamil = YouTubeRecipeService.build_recipe_query(
        meal_name="ragi dosa",
        dietary_type="vegetarian",
        cuisine="tamil",
        language="ta",
    )
    assert "healthy" in q_tamil
    assert "vegetarian" in q_tamil
    assert "ragi dosa" in q_tamil
    assert "Tamil" in q_tamil

    q_chicken = YouTubeRecipeService.build_recipe_query(
        meal_name="grilled chicken breast",
        dietary_type="chicken",
        cuisine="mediterranean",
        language="en",
    )
    assert "healthy" in q_chicken
    assert "grilled chicken" in q_chicken
    assert "Mediterranean" in q_chicken


def test_missing_api_key_returns_honest_fallback_search(app):
    """When API key is empty, service must return clean search URL without fabricated video IDs."""
    with app.app_context():
        app.config["YOUTUBE_API_KEY"] = ""
        res = YouTubeRecipeService.search_recipes(
            query="healthy oats porridge",
            language="en",
        )
        assert res is not None
        assert res["is_fallback"] is True
        assert "youtube.com/results?search_query=" in res["search_url"]
        assert len(res["videos"]) == 0  # No fake video IDs fabricated


def test_mock_successful_youtube_api_response(app):
    """Verify normalization of official YouTube Data API response."""
    mock_payload = {
        "items": [
            {
                "id": {"videoId": "test_vid_123"},
                "snippet": {
                    "title": "Quick 10-Minute High Protein Breakfast",
                    "channelTitle": "Healthy Chef",
                    "description": "Easy healthy breakfast recipe with eggs and greens.",
                    "thumbnails": {"medium": {"url": "https://img.youtube.com/vi/test_vid_123/mqdefault.jpg"}}
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = mock_payload

    with app.app_context():
        app.config["YOUTUBE_API_KEY"] = "mock_api_key_xyz"
        with patch("requests.get", return_value=mock_resp):
            res = YouTubeRecipeService.search_recipes(
                query="high protein breakfast",
                language="en",
            )
            assert res["is_fallback"] is False
            assert len(res["videos"]) == 1
            video = res["videos"][0]
            assert video["video_id"] == "test_vid_123"
            assert video["video_url"] == "https://www.youtube.com/watch?v=test_vid_123"
            assert "Healthy Chef" in video["channel"]
