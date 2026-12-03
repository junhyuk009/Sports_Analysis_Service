INSERT INTO team_cheer_info (
    team_id,
    team_name_en,
    cheer_message,
    primary_color
)
VALUES
    ('cmr7fp1wl2n8vrx06vpqq7nfg', 'Tottenham Hotspur', 'Come On You Spurs!', '#132257'),
    ('cmr7fpx0g2ybhrx06qvp1kldr', 'Newcastle United', 'Howay the Lads!', '#241F20'),
    ('cmr7hvaw43yv8rx0660amc6is', 'Everton', 'Nil Satis Nisi Optimum', '#003399'),
    ('cmr7hvaub3ytrrx0630woiniv', 'Leeds United', 'Marching On Together', '#FFCD00'),
    ('cmr7hvavx3yv2rx06nfvmg7e0', 'AFC Bournemouth', 'Up the Cherries!', '#DA291C'),
    ('cmr7hvawg3yvjrx06k5oxc15a', 'Brighton & Hove Albion', 'Up the Albion!', '#0057B8'),
    ('cmr7hvavf3yuprx06temiqo1m', 'Sunderland', 'Ha''way the Lads!', '#EB172B'),
    ('cmr7fpx0e2ybgrx06dajtxqc1', 'Manchester City', 'Come On City!', '#6CABDD'),
    ('cmr7hvad33yp7rx06q6tlbmde', 'Liverpool', 'You''ll Never Walk Alone', '#C8102E'),
    ('cmr7hvau13ytjrx06vg1zv4ib', 'Chelsea', 'Keep the Blue Flag Flying High', '#034694'),
    ('cmr7fp1wp2n8yrx061vxmb1a5', 'Manchester United', 'Glory Glory Man United', '#DA291C'),
    ('cmr7hvawd3yvgrx06qjdxxr4v', 'Aston Villa', 'Prepared', '#670E36'),
    ('cmr7hvawf3yvhrx06187wlp66', 'Nottingham Forest', 'You Reds!', '#DD0000'),
    ('cmr7huvou3t70rx060qqsehz2', 'Coventry City', 'Sky Blue Army', '#87CEEB'),
    ('cmr7foowe2kf3rx06u6eu3rhl', 'Arsenal FC', 'Victoria Concordia Crescit', '#EF0107'),
    ('cmr7huvol3t6urx06i4ajp14v', 'Hull City', 'Come On City!', '#F5A623'),
    ('cmr7huvom3t6vrx06c9cpxs1a', 'Ipswich Town', 'Tractor Boys!', '#005A9C'),
    ('cmr7hvaw63yvarx06ut7n85z0', 'Fulham', 'Come On You Whites!', '#FFFFFF'),
    ('cmr7hvaw93yvcrx06dt8w50gk', 'Brentford', 'Bee Together', '#E30613'),
    ('cmr7hvad43yp8rx06hrv9xvja', 'Crystal Palace', 'Eagles! Eagles!', '#1B458F')
ON CONFLICT (team_id)
DO UPDATE SET
    team_name_en = EXCLUDED.team_name_en,
    cheer_message = EXCLUDED.cheer_message,
    primary_color = EXCLUDED.primary_color,
    updated_at = CURRENT_TIMESTAMP;