"""
YouTube Recipe Discovery Service.
Dynamically searches YouTube for healthy, personalized recipe videos based on user
dietary preferences, regional cuisines, languages, and wellness context.
Gracefully falls back to direct YouTube search queries if the API key is not configured or quota is exceeded.
DOES NOT fabricate video IDs or expose API credentials to client applications.
"""

import time
import html
import urllib.parse
from typing import Dict, Any, List, Optional
import requests
from flask import current_app


class YouTubeRecipeService:
    """Service for searching and ranking YouTube recipe videos."""

    # In-memory query cache with TTL to protect API quota
    _CACHE: Dict[str, Dict[str, Any]] = {}
    CACHE_TTL_SECONDS = 3600  # 1 hour

    LANGUAGE_MAP = {
        "en": "English",
        "ta": "Tamil",
        "hi": "Hindi",
        "te": "Telugu",
        "ml": "Malayalam",
        "kn": "Kannada",
        "bn": "Bengali",
        "mr": "Marathi",
        "gu": "Gujarati",
    }

    CUISINE_MAP = {
        "south_indian": "South Indian",
        "tamil": "Tamil",
        "kerala": "Kerala",
        "andhra": "Andhra Telugu",
        "north_indian": "North Indian",
        "punjabi": "Punjabi",
        "bengali": "Bengali",
        "maharashtrian": "Maharashtrian",
        "gujarati": "Gujarati",
        "mediterranean": "Mediterranean",
        "continental": "Continental",
        "asian": "Asian",
        "japanese": "Japanese",
        "korean": "Korean",
        "mexican": "Mexican",
        "middle_eastern": "Middle Eastern",
        "global": "",
        "all": "",
    }

    @classmethod
    def build_recipe_query(
        cls,
        meal_name: str,
        dietary_type: Optional[str] = None,
        cuisine: Optional[str] = None,
        language: Optional[str] = "en",
    ) -> str:
        """
        Dynamically constructs an effective YouTube recipe search query.
        Example: "healthy vegetarian ragi dosa recipe South Indian Tamil"
        """
        tokens = ["healthy"]

        if dietary_type and dietary_type.lower() not in ["all", "balanced", "standard"]:
            clean_diet = dietary_type.replace("_", " ").lower()
            tokens.append(clean_diet)

        # Base meal name
        clean_meal = (meal_name or "").strip()
        if clean_meal:
            tokens.append(clean_meal)

        tokens.append("recipe")

        # Regional cuisine context
        if cuisine and cuisine.lower() in cls.CUISINE_MAP:
            cuisine_name = cls.CUISINE_MAP[cuisine.lower()]
            if cuisine_name and cuisine_name.lower() not in clean_meal.lower():
                tokens.append(cuisine_name)

        # Language preference
        lang_code = (language or "en").lower()
        if lang_code in cls.LANGUAGE_MAP and lang_code != "en":
            tokens.append(cls.LANGUAGE_MAP[lang_code])

        return " ".join(tokens).strip()

    @classmethod
    def search_recipes(
        cls,
        query: str,
        dietary_type: Optional[str] = None,
        cuisine: Optional[str] = None,
        language: Optional[str] = "en",
        max_results: int = 6,
    ) -> Dict[str, Any]:
        """
        Searches YouTube for videos matching the query.
        Returns a normalized result payload containing either video cards or a clean search fallback.
        """
        clean_query = (query or "").strip()
        if not clean_query:
            clean_query = "healthy balanced meal recipe"

        lang_code = (language or "en").lower()
        cache_key = f"{clean_query.lower()}:{lang_code}:{max_results}"

        # Check in-memory cache
        now = time.time()
        if cache_key in cls._CACHE:
            cached_entry = cls._CACHE[cache_key]
            if now - cached_entry["cached_at"] < cls.CACHE_TTL_SECONDS:
                return cached_entry["data"]

        api_key = current_app.config.get("YOUTUBE_API_KEY", "") if current_app else ""
        encoded_query = urllib.parse.quote_plus(clean_query)
        fallback_search_url = f"https://www.youtube.com/results?search_query={encoded_query}"

        # If API key is not configured, return honest search fallback without fabricating video IDs
        if not api_key:
            fallback_payload = {
                "query": clean_query,
                "is_fallback": True,
                "search_url": fallback_search_url,
                "label": "Find recipes on YouTube",
                "videos": [],
                "message": "Direct recipe search link ready for YouTube.",
            }
            cls._CACHE[cache_key] = {"cached_at": now, "data": fallback_payload}
            return fallback_payload

        # Query official YouTube Data API v3
        endpoint = "https://www.googleapis.com/youtube/v3/search"
        params = {
            "key": api_key,
            "part": "snippet",
            "q": clean_query,
            "type": "video",
            "maxResults": min(max_results, 10),
            "relevanceLanguage": lang_code if lang_code in cls.LANGUAGE_MAP else "en",
            "videoEmbeddable": "true",
        }

        # Apply regionCode when searching Indian regional cuisines or languages
        if lang_code in ["ta", "hi", "te", "ml", "kn", "bn", "mr", "gu"] or (cuisine and "indian" in cuisine.lower()):
            params["regionCode"] = "IN"

        try:
            resp = requests.get(endpoint, params=params, timeout=5.0)
            if resp.status_code == 200:
                data = resp.json()
                raw_items = data.get("items", [])
                videos = []
                for item in raw_items:
                    vid_id = item.get("id", {}).get("videoId")
                    if not vid_id:
                        continue
                    snippet = item.get("snippet", {})
                    thumbnails = snippet.get("thumbnails", {})
                    thumb_url = (
                        thumbnails.get("medium", {}).get("url")
                        or thumbnails.get("default", {}).get("url")
                        or f"https://i.ytimg.com/vi/{vid_id}/mqdefault.jpg"
                    )

                    videos.append({
                        "video_id": vid_id,
                        "title": html.unescape(snippet.get("title", "Recipe Video")),
                        "channel": html.unescape(snippet.get("channelTitle", "YouTube Creator")),
                        "description": snippet.get("description", "")[:120],
                        "thumbnail": thumb_url,
                        "video_url": f"https://www.youtube.com/watch?v={vid_id}",
                        "dietary_type": dietary_type or "balanced",
                        "cuisine": cuisine or "general",
                    })

                result_payload = {
                    "query": clean_query,
                    "is_fallback": len(videos) == 0,
                    "search_url": fallback_search_url,
                    "label": "Watch on YouTube" if videos else "Find recipes on YouTube",
                    "videos": videos,
                    "message": f"Found {len(videos)} videos" if videos else "Explore recipes directly on YouTube",
                }
                cls._CACHE[cache_key] = {"cached_at": now, "data": result_payload}
                return result_payload

            else:
                # API error (e.g. 403 quota exceeded) -> fallback safely
                if current_app:
                    current_app.logger.warning(
                        f"YouTube API error HTTP {resp.status_code}: {resp.text[:150]}. Falling back to search URL."
                    )
                fallback_payload = {
                    "query": clean_query,
                    "is_fallback": True,
                    "search_url": fallback_search_url,
                    "label": "Find recipes on YouTube",
                    "videos": [],
                    "message": "Explore curated recipe options directly on YouTube.",
                }
                cls._CACHE[cache_key] = {"cached_at": now, "data": fallback_payload}
                return fallback_payload

        except Exception as e:
            if current_app:
                current_app.logger.warning(f"YouTube search request exception: {e}. Falling back to search URL.")
            fallback_payload = {
                "query": clean_query,
                "is_fallback": True,
                "search_url": fallback_search_url,
                "label": "Find recipes on YouTube",
                "videos": [],
                "message": "Explore recipes directly on YouTube.",
            }
            cls._CACHE[cache_key] = {"cached_at": now, "data": fallback_payload}
            return fallback_payload
