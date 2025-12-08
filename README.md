# TelegramChatAnalytics

# Usage

Required:
- Python 3+

Install dependency
```
pip install pandas
```

Run:
```
python tg_chat_stats.py result.json
```

You'll get 30 top users output to console.
File chat_users_stats.csv will be created in current directory.

You may set own parameters:
## Save results to another file
```
python tg_chat_stats.py path/to/export.json -o my_stats.csv
```

## show 50 results in console
```
python tg_chat_stats.py result.json --top 50
```
