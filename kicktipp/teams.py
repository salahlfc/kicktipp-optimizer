"""Team names: one canonical key per club, plus display names and crests."""
import re
import unicodedata

ALIASES = {
    'bayern munich': 'bayern', 'fc bayern munchen': 'bayern', 'bayern munchen': 'bayern', 'fc bayern': 'bayern',
    'borussia dortmund': 'dortmund', 'b dortmund': 'dortmund', 'bvb': 'dortmund',
    'bayer leverkusen': 'leverkusen', 'bayer 04 leverkusen': 'leverkusen',
    'vfb stuttgart': 'stuttgart', 'fc augsburg': 'augsburg',
    'sc freiburg': 'freiburg', 'sport club freiburg': 'freiburg',
    'mgladbach': 'gladbach', 'm gladbach': 'gladbach', 'borussia monchengladbach': 'gladbach',
    'bor monchengladbach': 'gladbach', 'borussia m gladbach': 'gladbach', 'bor m gladbach': 'gladbach',
    'monchengladbach': 'gladbach',
    'werder bremen': 'bremen', 'sv werder bremen': 'bremen',
    'tsg hoffenheim': 'hoffenheim', 'tsg 1899 hoffenheim': 'hoffenheim', '1899 hoffenheim': 'hoffenheim',
    'schalke 04': 'schalke', 'fc schalke 04': 'schalke',
    'rb leipzig': 'leipzig', 'rasenballsport leipzig': 'leipzig',
    'union berlin': 'union', '1 fc union berlin': 'union',
    'fc koln': 'koln', '1 fc koln': 'koln', 'cologne': 'koln', 'koeln': 'koln', '1 fc koeln': 'koln',
    'ein frankfurt': 'frankfurt', 'eintracht frankfurt': 'frankfurt',
    'hamburg': 'hsv', 'hamburger sv': 'hsv',
    'sc paderborn 07': 'paderborn', 'sc paderborn': 'paderborn',
    'sv elversberg': 'elversberg', 'sv 07 elversberg': 'elversberg',
    'mainz 05': 'mainz', '1 fsv mainz 05': 'mainz', 'fsv mainz 05': 'mainz',
    'vfl wolfsburg': 'wolfsburg',
    'vfl bochum': 'bochum', 'vfl bochum 1848': 'bochum',
    '1 fc heidenheim': 'heidenheim', '1 fc heidenheim 1846': 'heidenheim', 'fc heidenheim': 'heidenheim',
    'hertha bsc': 'hertha', 'hertha berlin': 'hertha',
    'fortuna dusseldorf': 'dusseldorf', 'arminia bielefeld': 'bielefeld',
    '1 fc nurnberg': 'nurnberg', 'fc nurnberg': 'nurnberg', 'nuernberg': 'nurnberg',
    'spvgg greuther furth': 'furth', 'greuther furth': 'furth', 'spvgg greuther furth 1903': 'furth',
    'sv darmstadt 98': 'darmstadt', 'holstein kiel': 'kiel',
    'fc ingolstadt 04': 'ingolstadt', 'hannover 96': 'hannover',
    'st pauli': 'st pauli', 'fc st pauli': 'st pauli', 'fc st pauli 1910': 'st pauli',
}

NAMES = {
    'bayern': 'Bayern', 'dortmund': 'Dortmund', 'leverkusen': 'Leverkusen', 'stuttgart': 'Stuttgart',
    'augsburg': 'Augsburg', 'freiburg': 'Freiburg', 'gladbach': 'Gladbach', 'bremen': 'Bremen',
    'hoffenheim': 'Hoffenheim', 'schalke': 'Schalke', 'leipzig': 'Leipzig', 'union': 'Union',
    'koln': 'Köln', 'frankfurt': 'Frankfurt', 'hsv': 'HSV', 'paderborn': 'Paderborn',
    'elversberg': 'Elversberg', 'mainz': 'Mainz', 'wolfsburg': 'Wolfsburg', 'bochum': 'Bochum',
    'heidenheim': 'Heidenheim', 'hertha': 'Hertha', 'st pauli': 'St. Pauli', 'kiel': 'Kiel',
    'darmstadt': 'Darmstadt',
}

_W = 'https://upload.wikimedia.org/wikipedia/'
LOGOS = {
    'hsv': _W + 'commons/f/f7/Hamburger_SV_logo.svg',
    'gladbach': 'https://i.imgur.com/KSIk0Eu.png',
    'dortmund': _W + 'commons/thumb/6/67/Borussia_Dortmund_logo.svg/960px-Borussia_Dortmund_logo.svg.png',
    'elversberg': _W + 'commons/thumb/3/35/SV_Elversberg_Logo.svg/500px-SV_Elversberg_Logo.svg.png',
    'leipzig': 'https://i.imgur.com/Rpwsjz1.png',
    'augsburg': 'https://i.imgur.com/sdE62e2.png',
    'mainz': _W + 'commons/9/9e/Logo_Mainz_05.svg',
    'bayern': _W + 'commons/1/1f/Logo_FC_Bayern_M%C3%BCnchen_%282002%E2%80%932017%29.svg',
    'paderborn': _W + 'commons/6/67/SC_Paderborn_07_Logo_new.svg',
    'frankfurt': 'https://i.imgur.com/X8NFkOb.png',
    'stuttgart': 'https://i.imgur.com/v0tkpNx.png',
    'bremen': _W + 'commons/b/be/SV-Werder-Bremen-Logo.svg',
    'koln': _W + 'commons/0/01/1._FC_Koeln_Logo_2014%E2%80%93.svg',
    'leverkusen': _W + 'de/f/f7/Bayer_Leverkusen_Logo.svg',
    'freiburg': 'https://i.imgur.com/r3mvi0h.png',
    'union': _W + 'commons/4/44/1._FC_Union_Berlin_Logo.svg',
    'hoffenheim': 'https://i.imgur.com/gF0PfEl.png',
    'schalke': _W + 'commons/9/97/FC_Schalke_04_Logo.png',
}


def canonical(text):
    t = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().lower()
    t = ' '.join(re.sub(r'[^a-z0-9 ]', ' ', t).split())
    return ALIASES.get(t, t)


def name(key):
    return NAMES.get(key, key.title())
