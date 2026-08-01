// Lobby: create a game (vs AI and/or humans) or join an open one.

import { useEffect, useState } from "react";
import {
  api,
  dropFromSessionArchive,
  loadSessionArchive,
  type GameListEntry,
  type RaceDoc,
  type Session,
  type VictoryConditions,
} from "../api/client";
import { DEFAULT_RACE, RaceWizard } from "./RaceWizard";
import { DEFAULT_VICTORY, VictorySetup, enabledCount } from "./VictorySetup";

export function Lobby({ onEnter }: { onEnter: (s: Session) => void }) {
  const [games, setGames] = useState<GameListEntry[]>([]);
  const [archive, setArchive] = useState(loadSessionArchive);
  const [race, setRace] = useState<RaceDoc | null>(null);
  const [name, setName] = useState("My Game");
  const [playerName, setPlayerName] = useState("Player");
  const [size, setSize] = useState("small");
  const [aiCount, setAiCount] = useState(1);
  const [humanCount, setHumanCount] = useState(1);
  // null = the engine's default table (own 60% of planets)
  const [victory, setVictory] = useState<VictoryConditions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const victoryBroken =
    victory !== null &&
    (enabledCount(victory) === 0 ||
      victory.conditions_needed > enabledCount(victory));

  const refresh = () => {
    api.listGames().then(setGames).catch(() => setGames([]));
  };
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 5000);
    return () => clearInterval(id);
  }, []);

  const createGame = async () => {
    setBusy(true);
    setError(null);
    try {
      const players = [
        { name: playerName, is_ai: false, race },
        ...Array.from({ length: Math.max(0, humanCount - 1) }, (_, i) => ({
          name: `Player ${i + 2}`,
          is_ai: false,
        })),
        ...Array.from({ length: aiCount }, (_, i) => ({
          name: `AI ${i + 1}`,
          is_ai: true,
        })),
      ];
      const created = await api.createGame({
        name,
        galaxy_size: size,
        players,
        victory_conditions: victory,
      });
      onEnter({
        gameId: created.game_id,
        playerId: created.player_id,
        token: created.token,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const joinGame = async (gameId: string) => {
    setBusy(true);
    setError(null);
    try {
      const joined = await api.joinGame(gameId, playerName, race);
      onEnter({ gameId, playerId: joined.player_id, token: joined.token });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const deleteGame = async (gameId: string, gameName: string) => {
    const session = archive[gameId];
    if (!session) return;
    if (!window.confirm(`Delete "${gameName}"? This permanently removes the game and cannot be undone.`))
      return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteGame(gameId, session.token);
      dropFromSessionArchive(gameId);
      setArchive(loadSessionArchive());
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lobby">
      <h1>Stars! Remake</h1>
      {error && <p className="error">{error}</p>}

      <section className="panel">
        <h3>New game</h3>
        <div className="form-grid">
          <label>Game name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label>Your name <input value={playerName} onChange={(e) => setPlayerName(e.target.value)} /></label>
          <label>
            Galaxy{" "}
            <select value={size} onChange={(e) => setSize(e.target.value)}>
              <option value="small">small (100×100, ~20 planets)</option>
              <option value="medium">medium (200×200, ~50 planets)</option>
              <option value="large">large (400×400, ~100 planets)</option>
            </select>
          </label>
          <label>
            Human players{" "}
            <input
              type="number" min={1} max={8} value={humanCount}
              onChange={(e) => setHumanCount(Number(e.target.value))}
            />
          </label>
          <label>
            AI opponents{" "}
            <input
              type="number" min={0} max={8} value={aiCount}
              onChange={(e) => setAiCount(Number(e.target.value))}
            />
          </label>
        </div>
        <div className="button-row">
          <button
            onClick={() =>
              setRace(
                race ? null : { ...DEFAULT_RACE, name: `${playerName}'s Race` },
              )
            }
          >
            {race ? "Use default race" : "Customize race…"}
          </button>
        </div>
        {race && <RaceWizard race={race} onChange={setRace} />}
        <p className="muted">
          {race
            ? "This race is used when you create or join a game."
            : "Playing the default race."}
        </p>

        <div className="button-row">
          <button
            onClick={() => setVictory(victory ? null : { ...DEFAULT_VICTORY })}
          >
            {victory ? "Use standard victory" : "Victory conditions…"}
          </button>
        </div>
        {victory ? (
          <VictorySetup conditions={victory} onChange={setVictory} />
        ) : (
          <p className="muted">
            Standard victory: own 60% of the planets, nothing counts before
            turn {DEFAULT_VICTORY.min_turns}.
          </p>
        )}

        <button
          className="primary"
          disabled={busy || humanCount + aiCount < 2 || victoryBroken}
          onClick={createGame}
        >
          Create game
        </button>
        {humanCount + aiCount < 2 && (
          <p className="muted">A game needs at least 2 players.</p>
        )}
      </section>

      <section className="panel">
        <h3>Open games</h3>
        {games.length === 0 && <p className="muted">No games yet.</p>}
        <ul className="game-list">
          {games.map((g) => (
            <li key={g.game_id}>
              <span>
                <strong>{g.name}</strong> — {g.status}, turn {g.current_turn},{" "}
                {g.open_slots} open slot{g.open_slots === 1 ? "" : "s"}
              </span>
              <span className="game-actions">
                {archive[g.game_id] && (
                  <button
                    disabled={busy}
                    title="Re-enter this game with your saved seat"
                    onClick={() => onEnter(archive[g.game_id])}
                  >
                    Resume
                  </button>
                )}
                {g.status === "lobby" && g.open_slots > 0 && !archive[g.game_id] && (
                  <button disabled={busy} onClick={() => joinGame(g.game_id)}>
                    Join
                  </button>
                )}
                {archive[g.game_id] && (
                  <button
                    className="danger"
                    disabled={busy}
                    title="Delete this game permanently (creator only)"
                    onClick={() => deleteGame(g.game_id, g.name)}
                  >
                    Delete
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
