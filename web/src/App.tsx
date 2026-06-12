import { useState } from "react";
import { loadSession, saveSession, type Session } from "./api/client";
import { GameScreen } from "./GameScreen";
import { Lobby } from "./lobby/Lobby";
import { GameStoreProvider } from "./state/gameStore";

export default function App() {
  const [session, setSession] = useState<Session | null>(loadSession());

  const enter = (s: Session) => {
    saveSession(s);
    setSession(s);
  };
  const leave = () => {
    saveSession(null);
    setSession(null);
  };

  if (!session) return <Lobby onEnter={enter} />;
  return (
    <GameStoreProvider key={session.gameId}>
      <GameScreen session={session} onLeave={leave} />
    </GameStoreProvider>
  );
}
