from typing import List
from pydantic import BaseModel, Field
import requests
from bs4 import BeautifulSoup
import urllib.parse


class Pipe:
    class Valves(BaseModel):
        enable_duckduckgo: bool = Field(default=True)
        duckduckgo_results: int = Field(default=5)

    def __init__(self):
        self.type = "pipe"
        self.id = "duckduckgo_search"
        self.name = "DuckDuckGo Search"
        self.valves = self.Valves()

    def _extract_user_input(self, body: dict) -> str:
        messages = body.get("messages", [])
        if messages:
            last_message = messages[-1]
            if isinstance(last_message.get("content"), list):
                for item in last_message["content"]:
                    if item.get("type") == "text":
                        return item["text"]
            else:
                return last_message.get("content", "")
        return ""

    async def pipe(self, body: dict, **kwargs) -> str:
        if not self.valves.enable_duckduckgo:
            return "DuckDuckGo search is disabled in the settings."

        query = self._extract_user_input(body)
        if not query:
            return "No search query could be found in the last message."

        print(f"Searching DuckDuckGo for: '{query}'")
        return self._search_duckduckgo(query)

    def _search_duckduckgo(self, query: str) -> str:
        """
        Internal method to perform the web scraping of DuckDuckGo results.
        This version is corrected to be more reliable.
        """
        try:
            encoded_query = urllib.parse.quote(query)
            url = f"https://html.duckduckgo.com/html/?q={encoded_query}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
            }

            response = requests.get(url, headers=headers)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")
            
            # 1. Try multiple possible containers for the results
            results_list = soup.find_all("div", class_=["result__body", "result"])

            if not results_list:
                # 2. Fallback: If no containers are found, try to find all result links directly
                links = soup.find_all("a", class_=["result__a", ""])
                if links:
                    results_list = [link.parent for link in links if link.parent]
                else:
                    return f"No results found on DuckDuckGo for: {query}"

            num_results_to_return = self.valves.duckduckgo_results
            formatted_results = f"**DuckDuckGo Search Results for '{query}':**\n\n"
            count = 0
            seen_urls = set()

            for result in results_list:
                if count >= num_results_to_return:
                    break

                # 3. Use more flexible selectors for title and snippet
                title_tag = result.find("a", class_=["result__a", ""]) or result.find("a")
                snippet_tag = result.find("a", class_=["result__snippet", ""]) or result.find("div", class_=["result__snippet", ""])

                if title_tag and title_tag.has_attr("href"):
                    title = title_tag.get_text(strip=True)
                    snippet = snippet_tag.get_text(strip=True) if snippet_tag else "No snippet available."

                    link = title_tag["href"]
                    if link.startswith("/l/"):
                        link = f"https://duckduckgo.com{link}"

                    if link in seen_urls:
                        continue
                    
                    seen_urls.add(link)
                    count += 1
                    formatted_results += f"**{count}. {title}**\n"
                    formatted_results += f"   - **Snippet:** {snippet}\n"
                    formatted_results += f"   - **URL:** {link}\n\n"

            return (
                formatted_results.strip()
                if count > 0
                else f"No complete results could be parsed for: {query}"
            )

        except requests.exceptions.RequestException as e:
            return f"An error occurred with the network request to DuckDuckGo: {e}"
        except Exception as e:
            return f"An unexpected error occurred while searching DuckDuckGo: {e}"
