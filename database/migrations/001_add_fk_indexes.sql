CREATE INDEX IF NOT EXISTS idx_game_season_start_time ON public.game (fk_season, start_time);
CREATE INDEX IF NOT EXISTS idx_player_game_game ON public.player_game (fk_game);
CREATE INDEX IF NOT EXISTS idx_player_game_player ON public.player_game (fk_player);
CREATE INDEX IF NOT EXISTS idx_action_player_game ON public.action (fk_player_game);
