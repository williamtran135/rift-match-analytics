def parse_riot_id(riot_id):
    value = (riot_id or "").strip()
    separator = "#" if "#" in value else "-"
    if separator not in value:
        raise ValueError("Use a Riot ID in the form Game Name#TAG.")
    game_name, tag_line = (part.strip() for part in value.rsplit(separator, 1))
    if not game_name or not tag_line:
        raise ValueError("Use a Riot ID in the form Game Name#TAG.")
    return game_name, tag_line
