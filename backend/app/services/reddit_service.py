import os

from apify_client import ApifyClient
from dotenv import load_dotenv

load_dotenv()

key = os.getenv('APIFY_API_TOKEN')

if key is not None:
    client = ApifyClient(key)
else:
    raise ValueError("APIFY_API_TOKEN environment variable not set")


def query_reddit(query: str):
    run = client.actor('automation-lab/reddit-scraper').call(run_input={
        'searchQueries': [query],
        'maxPostsPerSource': 5,
        'sort': 'hot',
        'timeFilter': "week",
        'includeComments': False,
    })

    if run is None:
        raise RuntimeError("Apify actor run did not start")

    items = client.dataset(run.default_dataset_id).list_items().items
    return [item['selfText'] for item in items if 'selfText' in item]
