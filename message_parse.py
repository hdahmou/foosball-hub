import re
from datetime import datetime

id_position_map = {
    0: "RB",
    1: "RF",
    2: "BB",
    3: "BF"
}

def parse_game_string(input_string, secret_key):
    # Ensure the input string starts with the secret key
    if not input_string.startswith(secret_key):
        raise ValueError("Invalid input: Secret key mismatch")

    # Remove the secret key from the input string
    trimmed_input = input_string[len(secret_key):]

    # Regex pattern for validation
    pattern = r"^(\d{12})(\d{2})(\d{2})(\d{2})(\d{2})((?:\d{3}\d{1}[A-Za-z])*)$"
    match = re.match(pattern, trimmed_input)

    if not match:
        raise ValueError("Invalid format: Input does not match expected pattern")

    # Extract date and IDs
    date_str, id1, id2, id3, id4, substrings = match.groups()

    # Convert date string to datetime object
    try:
        date_obj = datetime.strptime("20" + date_str, "%Y%m%d%H%M%S")
    except ValueError:
        raise ValueError("Invalid format: Input does not match expected pattern")

    # Extract actions from substrings
    substring_pattern = r"(\d{3})(\d{1})([A-Za-z])"
    actions = []
    
    for sub_match in re.findall(substring_pattern, substrings):
        pos_index = int(sub_match[1])
        if pos_index not in id_position_map:
            raise ValueError("Invalid format: Input does not match expected pattern")
        
        actions.append((sub_match[0], id_position_map[pos_index], sub_match[2]))

    return {
        "date": date_obj,
        "ids": [id1, id2, id3, id4],
        "actions": actions
    }