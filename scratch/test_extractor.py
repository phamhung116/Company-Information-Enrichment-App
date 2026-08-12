import asyncio
import httpx
from bs4 import BeautifulSoup
from app.services.financial_extractor import extract_financial_data

async def main():
    url = "https://vng.com.vn/news/enterprise/bctn-thong-diep-nha-sang-lap.html"
    async with httpx.AsyncClient() as client:
        resp = await client.get(url)
        resp.raise_for_status()
        html = resp.content
        
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    
    print(f"Extracted {len(text)} characters of text from {url}")
    print("Calling Gemini API...")
    
    try:
        financials = await extract_financial_data(text)
        print("Result:", financials)
    except Exception as e:
        print("Error calling Gemini API:", e)

if __name__ == "__main__":
    asyncio.run(main())
