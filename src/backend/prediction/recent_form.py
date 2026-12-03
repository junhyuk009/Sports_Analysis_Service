"""Latest completed EPL form for display, independent of model training history."""
from datetime import datetime, timedelta, timezone
from . import goal_api_predict_final as goal


def recent_form(api_key, team_names, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=120)
    games = {name: {} for name in team_names}
    # League feed shares each page's existing 10-minute persistent request cache.
    for offset in range(0, 1000, 50):
        payload = goal._get_page(f'/leagues/{goal.EPL_ID}/results', api_key, offset)
        batch = payload['data']
        dates = []
        for match in batch:
            if match.get('leagueId') != goal.EPL_ID or match.get('matchStatus') != 'FINISHED':
                continue
            try:
                stamp = str(match['matchDate'])
                if len(stamp) == 10:
                    stamp += 'T' + (match.get('matchTime') or '00:00')
                day = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
                if day.tzinfo is None:
                    day = day.replace(tzinfo=timezone.utc)
                dates.append(day)
                if not cutoff <= day <= now:
                    continue
                home = goal.canonical_team(match['homeTeamName'])
                away = goal.canonical_team(match['awayTeamName'])
                raw = (match.get('homeTeamFtScore'), match.get('awayTeamFtScore'))
                if any(v is None or isinstance(v, bool) for v in raw):
                    continue
                hg, ag = (int(str(v)) for v in raw)
                if min(hg, ag) < 0:
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            identity = (day, home, away)
            for team, gf, ga in ((home, hg, ag), (away, ag, hg)):
                if team in games:
                    games[team][identity] = (day, gf, ga)
        if (not batch or not payload.get('pagination', {}).get('hasMore', False)
                or all(len(rows) >= 5 for rows in games.values())
                or (dates and max(dates) < cutoff)):
            break

    stats = {}
    for name, matches in games.items():
        rows = sorted(matches.values(), key=lambda row: row[0])[-5:]
        stats[name] = {
            'form': ' '.join('승' if gf > ga else '무' if gf == ga else '패' for _, gf, ga in rows) or '—',
            'goals': f'{sum(gf for _, gf, _ in rows)/len(rows):.2f}' if rows else '—',
            'conceded': f'{sum(ga for _, _, ga in rows)/len(rows):.2f}' if rows else '—',
            'recentMatchCount': len(rows),
            'recentMatches': [{'date': day.isoformat(), 'goals': gf, 'conceded': ga} for day, gf, ga in rows],
        }
    return stats
