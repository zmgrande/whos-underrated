"""
values.py — what is each player actually worth on the court?

    advanced_table(html) -> DataFrame      PER, WS, VORP from Basketball-Reference
                                           (pandas.read_html; TOT row for traded players)
    net_rating_table(season) -> DataFrame  net rating from nba_api
    player_crosswalk(...) -> DataFrame     NBA player_id <-> bbref_id
"""
