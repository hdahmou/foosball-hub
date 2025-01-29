import re
from datetime import datetime

id_position_map = {
    0: "RB",
    1: "RF",
    2: "BB",
    3: "BF"
}

def parse_game_string(input_string):
    # Regex pattern to match the input format
    pattern = r"^(\d{12})(\d{2})(\d{2})(\d{2})(\d{2})((?:\d{3}\d{1}[A-Za-z])*)$"
    match = re.match(pattern, input_string)

    if not match:
        raise ValueError("Input string does not match the expected format.")

    # Extract date and IDs
    date_str, id1, id2, id3, id4, substrings = match.groups()

    # Convert date string to datetime object
    try:
        date_obj = datetime.strptime("20"+date_str, "%Y%m%d%H%M%S")
    except ValueError:
        raise ValueError("Invalid date format in the input string.")

    # Extract substrings of the format NNNC and separate components
    substring_pattern = r"(\d{3})(\d{1})([A-Za-z])"
    actions = [
        (match[0], id_position_map[int(match[1])], match[2])
        for match in re.findall(substring_pattern, substrings)
    ]
    
    return {
        "date": date_obj,
        "ids": [id1, id2, id3, id4],
        "actions": actions
    }