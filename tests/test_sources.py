import unittest
from unittest.mock import Mock, patch

from api.sources import search_medlineplus


class MedlinePlusSourceTests(unittest.TestCase):
    @patch("api.sources.requests.get")
    def test_extracts_clean_title_and_summary(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.content = b"""<?xml version="1.0"?>
            <nlmSearchResult><list><document rank="1" url="https://medlineplus.gov/asthma.html">
            <content name="title">&lt;span&gt;Asthma&lt;/span&gt;</content>
            <content name="FullSummary">What is &lt;span&gt;asthma&lt;/span&gt;? &lt;p&gt;A lung disease.&lt;/p&gt;</content>
            </document></list></nlmSearchResult>"""
        get.return_value = response

        result = search_medlineplus("asthma")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Asthma")
        self.assertEqual(result[0]["content"], "What is asthma ? A lung disease.")
        self.assertEqual(result[0]["url"], "https://medlineplus.gov/asthma.html")


if __name__ == "__main__":
    unittest.main()
