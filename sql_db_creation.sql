-- Create Player table
CREATE TABLE Player (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) UNIQUE NOT NULL
);

-- Create ActionType table
CREATE TABLE ActionType (
    id INTEGER PRIMARY KEY,
    name VARCHAR(255) NOT NULL
);

-- Create Game table
CREATE TABLE Game (
    id SERIAL PRIMARY KEY,
    date TIMESTAMP NOT NULL,
    RB INTEGER REFERENCES Player(id),
    RF INTEGER REFERENCES Player(id),
    BB INTEGER REFERENCES Player(id),
    BF INTEGER REFERENCES Player(id)
);

-- Create Action table
CREATE TABLE Action (
    id SERIAL PRIMARY KEY,
    time INTEGER NOT NULL,
    action_type_id INTEGER REFERENCES ActionType(id),
    position VARCHAR(2) CHECK (position IN ('RB', 'RF', 'BB', 'BF')),
    game_id INTEGER REFERENCES Game(id),
    CONSTRAINT valid_time CHECK (time >= 0)
);

-- Create indexes for foreign keys to improve query performance
CREATE INDEX idx_game_rb ON Game(RB);
CREATE INDEX idx_game_rf ON Game(RF);
CREATE INDEX idx_game_bb ON Game(BB);
CREATE INDEX idx_game_bf ON Game(BF);
CREATE INDEX idx_action_game ON Action(game_id);
CREATE INDEX idx_action_type ON Action(action_type_id);