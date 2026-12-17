"""Play definitions shared by every play-by-play aggregate (trenches, game model, game environment, recap).

Explosive plays follow Sharp Football Analysis's box scores: a pass of EXPLOSIVE_PASS or more yards (a sack never
counts) or a run of EXPLOSIVE_RUN or more. Checked against all 30 team-games on its Week 14 advanced box-score page
(its "Explosive plays" column), nflverse play-by-play counts: passes 15+ / runs 10+ matched 20 of 30 exactly and missed
by 0.4 on average; our earlier 20+ / 10+ matched 1 of 30 and undercounted by 3 a game. Other 15/12/16/17/18/20-yard
pass and 10/12/15-yard run combinations fit worse.

The values are read at call time (module attribute, not copied names) so a training run can try another threshold.
"""
EXPLOSIVE_PASS = 15
EXPLOSIVE_RUN = 10
