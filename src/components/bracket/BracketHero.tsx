"use client";

import { useMemo, useState } from "react";
import TeamLogo from "@/components/TeamLogo";
import type {
  BracketFormat,
  BracketTeam,
  BracketView,
  Predictions,
} from "@/lib/predictions";
import { pct } from "@/components/predictions/format";

const FORMATS: {
  id: BracketFormat;
  label: string;
  blurb: string;
}[] = [
  {
    id: "real",
    label: "Real CFP",
    blurb:
      "2026–27 rules: ACC / Big Ten / Big 12 / SEC champs + the top Group of 5 champ + at-larges (Notre Dame auto if top-12). Seeded by the latest committee poll — or our committee emulator when a poll isn’t locked yet.",
  },
  {
    id: "merit",
    label: "Pure Merit",
    blurb:
      "Ignores the committee. Seeds the current Pure Merit top 12 straight (1 vs the 8/9 winner, etc.). Same bowls and dates — different who gets in and where they’re seeded.",
  },
];

function bySeed(field: BracketTeam[]): Record<number, BracketTeam> {
  return Object.fromEntries(field.map((t) => [t.seed, t]));
}

function TeamChip({
  team,
  seed,
  dimmed,
  compact,
}: {
  team: BracketTeam | undefined;
  seed: number;
  dimmed?: boolean;
  compact?: boolean;
}) {
  if (!team) {
    return (
      <div className={`flex items-center gap-2 ${dimmed ? "opacity-45" : ""}`}>
        <span className="font-mono text-[10px] text-muted-foreground">#{seed}</span>
        <span className="text-xs text-muted-foreground">TBD</span>
      </div>
    );
  }
  return (
    <div
      className={`flex min-w-0 items-center gap-2 ${dimmed ? "opacity-45 grayscale-[35%]" : ""}`}
    >
      <span className="w-5 shrink-0 font-mono text-[10px] font-semibold text-primary">
        {seed}
      </span>
      <TeamLogo team={team} size={compact ? 18 : 22} />
      <div className="min-w-0 flex-1">
        <p className={`truncate font-semibold leading-tight ${compact ? "text-xs" : "text-sm"}`}>
          {team.school}
        </p>
        {team.projected && (
          <p className="font-mono text-[9px] uppercase tracking-wider text-muted-foreground">
            Projected
            {team.autoBid ? " · auto-bid" : ""}
          </p>
        )}
      </div>
    </div>
  );
}

function MatchCard({
  title,
  subtitle,
  left,
  right,
  leftSeed,
  rightSeed,
  pLeft,
  projectedWinnerSeed,
  projected,
}: {
  title: string;
  subtitle: string;
  left?: BracketTeam;
  right?: BracketTeam;
  leftSeed: number;
  rightSeed: number;
  pLeft: number;
  projectedWinnerSeed: number;
  projected: boolean;
}) {
  const leftWins = projectedWinnerSeed === leftSeed;
  return (
    <article
      className={`rounded-lg border px-3 py-2.5 ${
        projected
          ? "border-dashed border-border/80 bg-card/40"
          : "border-border bg-card"
      }`}
    >
      <div className="mb-2 flex items-start justify-between gap-2">
        <div>
          <p className="font-mono text-[9px] uppercase tracking-[0.18em] text-primary">
            {title}
          </p>
          <p className="text-[11px] leading-snug text-muted-foreground">{subtitle}</p>
        </div>
        {projected && (
          <span className="shrink-0 rounded border border-border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-muted-foreground">
            Model path
          </span>
        )}
      </div>
      <div className="space-y-2">
        <div
          className={`rounded-md px-1.5 py-1 ${leftWins && projected ? "bg-muted/40" : ""}`}
        >
          <TeamChip team={left} seed={leftSeed} dimmed={projected && !leftWins} />
          <p className="mt-0.5 pl-7 font-mono text-[10px] text-muted-foreground">
            {pct(pLeft)} to advance
          </p>
        </div>
        <div
          className={`rounded-md px-1.5 py-1 ${!leftWins && projected ? "bg-muted/40" : ""}`}
        >
          <TeamChip team={right} seed={rightSeed} dimmed={projected && leftWins} />
          <p className="mt-0.5 pl-7 font-mono text-[10px] text-muted-foreground">
            {pct(1 - pLeft)} to advance
          </p>
        </div>
      </div>
    </article>
  );
}

export default function BracketHero({ predictions }: { predictions: Predictions }) {
  const [format, setFormat] = useState<BracketFormat>("real");
  const bracket = predictions.brackets?.[format];
  const active = FORMATS.find((f) => f.id === format)!;

  const seeds = useMemo(
    () => (bracket ? bySeed(bracket.field) : ({} as Record<number, BracketTeam>)),
    [bracket],
  );

  if (!bracket) {
    return (
      <section className="mt-4 rounded-lg border border-dashed border-border bg-card/40 px-4 py-8 text-sm text-muted-foreground">
        Bracket data isn’t in this predictions file yet. Run a fresh{" "}
        <span className="font-mono text-foreground">cfbml predict</span> to publish it.
      </section>
    );
  }

  const champ = bracket.projectedChampion;
  const r1 = Object.fromEntries(bracket.rounds.firstRound.map((g) => [g.slot, g]));
  const qf = Object.fromEntries(
    bracket.rounds.quarterfinals.map((g) => [g.byeSeed, g]),
  );
  const sf = Object.fromEntries(bracket.rounds.semifinals.map((g) => [g.id, g]));
  const title = bracket.rounds.championship;

  return (
    <section className="mt-4" aria-label="College Football Playoff bracket">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-[10px] uppercase tracking-[0.25em] text-primary">
            {bracket.source === "official" ? "Official field" : "Projected bracket"}
            {" · "}
            Selection {bracket.selectionSunday}
          </p>
          <h2 className="mt-1 text-2xl font-extrabold tracking-tight sm:text-3xl">
            {format === "real" ? "Real CFP" : "Pure Merit"}{" "}
            <span className="text-gold-gradient">bracket</span>
          </h2>
        </div>
        <div
          role="tablist"
          aria-label="Bracket format"
          className="inline-flex rounded-full border border-border p-0.5 text-xs"
        >
          {FORMATS.map((f) => (
            <button
              key={f.id}
              role="tab"
              aria-selected={format === f.id}
              onClick={() => setFormat(f.id)}
              className={`rounded-full px-3 py-1.5 font-semibold transition-colors ${
                format === f.id
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      <p className="mt-3 max-w-3xl text-sm leading-relaxed text-muted-foreground">
        {active.blurb}
      </p>
      <p className="mt-1 max-w-3xl text-xs text-muted-foreground">{bracket.note}</p>

      {/* Projected champion callout — clearly model / grey */}
      <div className="mt-5 flex flex-wrap items-center gap-4 rounded-lg border border-dashed border-border bg-muted/20 px-4 py-3 opacity-90">
        <div className="flex items-center gap-3">
          <TeamLogo
            team={{ school: champ.school, logo: champ.logo, color: champ.color }}
            size={40}
          />
          <div>
            <p className="font-mono text-[9px] uppercase tracking-[0.2em] text-muted-foreground">
              Projected champion · model path
            </p>
            <p className="text-lg font-bold text-foreground/80">
              #{champ.seed} {champ.school}
            </p>
          </div>
        </div>
        <p className="font-mono text-sm text-muted-foreground">
          Path odds {pct(champ.pathProb, 1)}
          <span className="mx-2 text-border">·</span>
          Grey slots below are projected winners, not results
        </p>
      </div>

      {/* Bracket columns */}
      <div className="mt-6 overflow-x-auto pb-2">
        <div className="grid min-w-[980px] grid-cols-4 gap-3">
          {/* First round */}
          <div className="space-y-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
              First round · Dec 18–19
            </p>
            {(["5v12", "8v9", "6v11", "7v10"] as const).map((slot) => {
              const g = r1[slot];
              if (!g) return null;
              return (
                <MatchCard
                  key={g.id}
                  title={g.bowl}
                  subtitle={`${g.dateLabel} · ${g.venue}`}
                  left={seeds[g.homeSeed]}
                  right={seeds[g.awaySeed]}
                  leftSeed={g.homeSeed}
                  rightSeed={g.awaySeed}
                  pLeft={g.pHome}
                  projectedWinnerSeed={g.projectedWinnerSeed}
                  projected
                />
              );
            })}
          </div>

          {/* Quarterfinals */}
          <div className="space-y-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
              Quarterfinals · bowls
            </p>
            <p className="text-[11px] text-muted-foreground">
              Seeds 1–4 have byes. Provisional bowl map until No. 1 picks its site.
            </p>
            {([1, 4, 2, 3] as const).map((bye) => {
              const g = qf[bye];
              if (!g) return null;
              return (
                <MatchCard
                  key={g.id}
                  title={g.bowl}
                  subtitle={`${g.dateLabel} · ${g.venue} · #${bye} bye vs ${g.oppSeed}-seed`}
                  left={seeds[g.byeSeed]}
                  right={seeds[g.oppSeed]}
                  leftSeed={g.byeSeed}
                  rightSeed={g.oppSeed}
                  pLeft={g.pBye}
                  projectedWinnerSeed={g.projectedWinnerSeed}
                  projected
                />
              );
            })}
          </div>

          {/* Semifinals */}
          <div className="space-y-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
              Semifinals
            </p>
            {(["sf_1v4", "sf_2v3"] as const).map((id) => {
              const g = sf[id];
              if (!g) return null;
              return (
                <MatchCard
                  key={g.id}
                  title={g.bowl}
                  subtitle={`${g.dateLabel} · ${g.venue}`}
                  left={seeds[g.seedA]}
                  right={seeds[g.seedB]}
                  leftSeed={g.seedA}
                  rightSeed={g.seedB}
                  pLeft={g.pA}
                  projectedWinnerSeed={g.projectedWinnerSeed}
                  projected
                />
              );
            })}
          </div>

          {/* Championship */}
          <div className="space-y-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
              Championship
            </p>
            <MatchCard
              title={title.bowl}
              subtitle={`${title.dateLabel} · ${title.venue}`}
              left={seeds[title.seedA]}
              right={seeds[title.seedB]}
              leftSeed={title.seedA}
              rightSeed={title.seedB}
              pLeft={title.pA}
              projectedWinnerSeed={title.projectedWinnerSeed}
              projected
            />
            <div className="rounded-lg border border-dashed border-border/70 bg-muted/15 px-3 py-3 opacity-80">
              <p className="font-mono text-[9px] uppercase tracking-[0.2em] text-muted-foreground">
                Projected champion
              </p>
              <div className="mt-2">
                <TeamChip team={seeds[champ.seed]} seed={champ.seed} />
              </div>
              <p className="mt-2 font-mono text-xs text-muted-foreground">
                {pct(champ.pathProb, 1)} along this path
              </p>
            </div>
          </div>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-3 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-primary" />
          Solid / unlabeled = locked seed identity when official
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full border border-dashed border-muted-foreground" />
          Dashed + “Projected” = not official yet · grey = model-advancing side
        </span>
      </div>
    </section>
  );
}
