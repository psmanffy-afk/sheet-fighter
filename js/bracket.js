// Pure single-elimination bracket helpers shared by the app and the verifier.

export function buildBracket(kind, entrants, playerId = null) {
  const rounds = [
    [
      { a: entrants[0], b: entrants[1], winner: null },
      { a: entrants[2], b: entrants[3], winner: null },
      { a: entrants[4], b: entrants[5], winner: null },
      { a: entrants[6], b: entrants[7], winner: null },
    ],
    [
      { a: null, b: null, winner: null },
      { a: null, b: null, winner: null },
    ],
    [{ a: null, b: null, winner: null }],
  ];
  return {
    kind,
    entrants: [...entrants],
    rounds,
    roundIndex: 0,
    champion: null,
    eliminated: false,
    playerId,
    busy: false,
    finalists: null,
  };
}

export function advanceBracketRound(t, rIdx) {
  const round = t.rounds[rIdx];
  if (!round || !round.every((match) => match.winner)) return false;
  if (rIdx === t.rounds.length - 1) {
    t.champion = round[0].winner;
    return true;
  }
  const next = t.rounds[rIdx + 1];
  for (let i = 0; i < next.length; i += 1) {
    next[i].a = round[i * 2].winner;
    next[i].b = round[i * 2 + 1].winner;
  }
  return true;
}
