# TopWikiBot

A set of small Python bots that post daily highlights and pageview statistics from Wikipedia to Bluesky. 
They run on a schedule with GitHub Actions.

Follow the bot at [@bestofwikipedia.bsky.social](https://bsky.app/profile/bestofwikipedia.bsky.social).

## What it posts

| Post | Content | Schedule (UTC) |
|---|---|---|
| **Featured Article** | The Featured Article of the Day | Daily, 12:00 |
| **Picture of the Day** | Today's Picture of the Day, with its description and credits | Daily, 15:00 |
| **Top 5 reads (day)** | The five most-viewed articles of the previous day | Daily, 14:00 |
| **Top 5 reads (week)** | The five most-viewed articles over the past seven days | Mondays, 16:00 |
| **Top 5 reads (month)** | The five most-viewed articles of the previous month | 1st of the month, 17:00 |
| **Top 100 reads (yearly)** | The hundred most-viewed articles of the previous year | 1st of January, 18:00 |

## Features

- **Rich text:** each article title links straight to its Wikipedia page, and every post mentions [@wikipedia.org](https://bsky.app/profile/wikipedia.org).
- **Link cards:** the Featured Article and top-reads posts include a card with the article's title, description and image (for top reads, this is the #1 article).
- **Pictures and Videos:**
  - Images included, within Bluesky's limits.
  - Videos and animated GIFs. Videos longer than 10 minutes are trimmed.
  - The picture's description, file type and credits go into the alt text.

## Dependencies

- [requests](https://pypi.org/project/requests/)
- [beautifulsoup4](https://pypi.org/project/beautifulsoup4/)
- [Pillow](https://pypi.org/project/pillow/)
- [python-dotenv](https://pypi.org/project/python-dotenv/)
- [ffmpeg-python](https://pypi.org/project/ffmpeg-python/) (Picture of the Day only)

## Credits

Inspired by [@topwikinl](https://twitter.com/topwikinl), [@wiki-potd.bsky.social](https://bsky.app/profile/wiki-potd.bsky.social) and the examples from [bluesky-social](https://github.com/bluesky-social).

All content posted by the bot comes from Wikipedia and Wikimedia Commons and stays under its original license. 
The Picture of the Day credits are included in every post.

## Author

Axel Janssen