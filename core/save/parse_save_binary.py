"""FireRed/LeafGreen Save File Parser for Nuzlocke Helper"""
import struct

import os
SAV_PATH = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav'))

SECTION_SIZE = 4096
NUM_SECTIONS = 14
SLOT_SIZE = SECTION_SIZE * NUM_SECTIONS

# Gen 3 character map
CHARMAP = {}
for i in range(26): CHARMAP[0xBB + i] = chr(ord('A') + i)
for i in range(26): CHARMAP[0xD5 + i] = chr(ord('a') + i)
for i in range(10): CHARMAP[0xA1 + i] = str(i)
CHARMAP.update({0x00:' ', 0xAB:'!', 0xAC:'?', 0xAD:'.', 0xAE:'-', 0xB0:'…',
                0xB5:'♂', 0xB6:'♀', 0xB8:',', 0xBA:'/', 0xF0:':', 0xFF:''})

def decode_str(data):
    r = ''
    for b in data:
        if b == 0xFF: break
        r += CHARMAP.get(b, '?')
    return r

NATURES = ['Hardy','Lonely','Brave','Adamant','Naughty','Bold','Docile','Relaxed',
           'Impish','Lax','Timid','Hasty','Serious','Jolly','Naive','Modest','Mild',
           'Quiet','Bashful','Rash','Calm','Gentle','Sassy','Careful','Quirky']

NATURE_MODS = {'Lonely':'+Atk/-Def','Brave':'+Atk/-Spd','Adamant':'+Atk/-SpA','Naughty':'+Atk/-SpD',
    'Bold':'+Def/-Atk','Relaxed':'+Def/-Spd','Impish':'+Def/-SpA','Lax':'+Def/-SpD',
    'Timid':'+Spd/-Atk','Hasty':'+Spd/-Def','Jolly':'+Spd/-SpA','Naive':'+Spd/-SpD',
    'Modest':'+SpA/-Atk','Mild':'+SpA/-Def','Quiet':'+SpA/-Spd','Rash':'+SpA/-SpD',
    'Calm':'+SpD/-Atk','Gentle':'+SpD/-Def','Sassy':'+SpD/-Spd','Careful':'+SpD/-SpA'}

SUBSTRUCT_ORDER = [
    [0,1,2,3],[0,1,3,2],[0,2,1,3],[0,3,1,2],[0,2,3,1],[0,3,2,1],
    [1,0,2,3],[1,0,3,2],[2,0,1,3],[3,0,1,2],[2,0,3,1],[3,0,2,1],
    [1,2,0,3],[1,3,0,2],[2,1,0,3],[3,1,0,2],[2,3,0,1],[3,2,0,1],
    [1,2,3,0],[1,3,2,0],[2,1,3,0],[3,1,2,0],[2,3,1,0],[3,2,1,0],
]

SPECIES = ['???',
    'Bulbasaur','Ivysaur','Venusaur','Charmander','Charmeleon','Charizard',
    'Squirtle','Wartortle','Blastoise','Caterpie','Metapod','Butterfree',
    'Weedle','Kakuna','Beedrill','Pidgey','Pidgeotto','Pidgeot',
    'Rattata','Raticate','Spearow','Fearow','Ekans','Arbok',
    'Pikachu','Raichu','Sandshrew','Sandslash','Nidoran F','Nidorina',
    'Nidoqueen','Nidoran M','Nidorino','Nidoking','Clefairy','Clefable',
    'Vulpix','Ninetales','Jigglypuff','Wigglytuff','Zubat','Golbat',
    'Oddish','Gloom','Vileplume','Paras','Parasect','Venonat','Venomoth',
    'Diglett','Dugtrio','Meowth','Persian','Psyduck','Golduck',
    'Mankey','Primeape','Growlithe','Arcanine','Poliwag','Poliwhirl',
    'Poliwrath','Abra','Kadabra','Alakazam','Machop','Machoke','Machamp',
    'Bellsprout','Weepinbell','Victreebel','Tentacool','Tentacruel',
    'Geodude','Graveler','Golem','Ponyta','Rapidash','Slowpoke','Slowbro',
    'Magnemite','Magneton',"Farfetch'd",'Doduo','Dodrio','Seel','Dewgong',
    'Grimer','Muk','Shellder','Cloyster','Gastly','Haunter','Gengar',
    'Onix','Drowzee','Hypno','Krabby','Kingler','Voltorb','Electrode',
    'Exeggcute','Exeggutor','Cubone','Marowak','Hitmonlee','Hitmonchan',
    'Lickitung','Koffing','Weezing','Rhyhorn','Rhydon','Chansey',
    'Tangela','Kangaskhan','Horsea','Seadra','Goldeen','Seaking',
    'Staryu','Starmie','Mr. Mime','Scyther','Jynx','Electabuzz','Magmar',
    'Pinsir','Tauros','Magikarp','Gyarados','Lapras','Ditto','Eevee',
    'Vaporeon','Jolteon','Flareon','Porygon','Omanyte','Omastar',
    'Kabuto','Kabutops','Aerodactyl','Snorlax','Articuno','Zapdos',
    'Moltres','Dratini','Dragonair','Dragonite','Mewtwo','Mew',
    # Gen 2
    'Chikorita','Bayleef','Meganium','Cyndaquil','Quilava','Typhlosion',
    'Totodile','Croconaw','Feraligatr','Sentret','Furret','Hoothoot',
    'Noctowl','Ledyba','Ledian','Spinarak','Ariados','Crobat',
    'Chinchou','Lanturn','Pichu','Cleffa','Igglybuff','Togepi','Togetic',
    'Natu','Xatu','Mareep','Flaaffy','Ampharos','Bellossom','Marill',
    'Azumarill','Sudowoodo','Politoed','Hoppip','Skiploom','Jumpluff',
    'Aipom','Sunkern','Sunflora','Yanma','Wooper','Quagsire',
    'Espeon','Umbreon','Murkrow','Slowking','Misdreavus','Unown',
    'Wobbuffet','Girafarig','Pineco','Forretress','Dunsparce','Gligar',
    'Steelix','Snubbull','Granbull','Qwilfish','Scizor','Shuckle',
    'Heracross','Sneasel','Teddiursa','Ursaring','Slugma','Magcargo',
    'Swinub','Piloswine','Corsola','Remoraid','Octillery','Delibird',
    'Mantine','Skarmory','Houndour','Houndoom','Kingdra','Phanpy',
    'Donphan','Porygon2','Stantler','Smeargle','Tyrogue','Hitmontop',
    'Smoochum','Elekid','Magby','Miltank','Blissey','Raikou','Entei',
    'Suicune','Larvitar','Pupitar','Tyranitar','Lugia','Ho-Oh','Celebi',
    # Gen 3
    'Treecko','Grovyle','Sceptile','Torchic','Combusken','Blaziken',
    'Mudkip','Marshtomp','Swampert','Poochyena','Mightyena','Zigzagoon',
    'Linoone','Wurmple','Silcoon','Beautifly','Cascoon','Dustox',
    'Lotad','Lombre','Ludicolo','Seedot','Nuzleaf','Shiftry',
    'Taillow','Swellow','Wingull','Pelipper','Ralts','Kirlia',
    'Gardevoir','Surskit','Masquerain','Shroomish','Breloom','Slakoth',
    'Vigoroth','Slaking','Nincada','Ninjask','Shedinja','Whismur',
    'Loudred','Exploud','Makuhita','Hariyama','Azurill','Nosepass',
    'Skitty','Delcatty','Sableye','Mawile','Aron','Lairon','Aggron',
    'Meditite','Medicham','Electrike','Manectric','Plusle','Minun',
    'Volbeat','Illumise','Roselia','Gulpin','Swalot','Carvanha',
    'Sharpedo','Wailmer','Wailord','Numel','Camerupt','Torkoal',
    'Spoink','Grumpig','Spinda','Trapinch','Vibrava','Flygon',
    'Cacnea','Cacturne','Swablu','Altaria','Zangoose','Seviper',
    'Lunatone','Solrock','Barboach','Whiscash','Corphish','Crawdaunt',
    'Baltoy','Claydol','Lileep','Cradily','Anorith','Armaldo',
    'Feebas','Milotic','Castform','Kecleon','Shuppet','Banette',
    'Duskull','Dusclops','Tropius','Chimecho','Absol','Wynaut',
    'Snorunt','Glalie','Spheal','Sealeo','Walrein','Clamperl',
    'Huntail','Gorebyss','Relicanth','Luvdisc','Bagon','Shelgon',
    'Salamence','Beldum','Metang','Metagross','Regirock','Regice',
    'Registeel','Latias','Latios','Kyogre','Groudon','Rayquaza',
    'Jirachi','Deoxys',
]

MOVES = ['(none)',
    'Pound','Karate Chop','Double Slap','Comet Punch','Mega Punch',
    'Pay Day','Fire Punch','Ice Punch','Thunder Punch','Scratch',
    'Vise Grip','Guillotine','Razor Wind','Swords Dance','Cut',
    'Gust','Wing Attack','Whirlwind','Fly','Bind','Slam','Vine Whip',
    'Stomp','Double Kick','Mega Kick','Jump Kick','Rolling Kick',
    'Sand Attack','Headbutt','Horn Attack','Fury Attack','Horn Drill',
    'Tackle','Body Slam','Wrap','Take Down','Thrash','Double-Edge',
    'Tail Whip','Poison Sting','Twineedle','Pin Missile','Leer',
    'Bite','Growl','Roar','Sing','Supersonic','Sonic Boom','Disable',
    'Acid','Ember','Flamethrower','Mist','Water Gun','Hydro Pump',
    'Surf','Ice Beam','Blizzard','Psybeam','Bubble Beam','Aurora Beam',
    'Hyper Beam','Peck','Drill Peck','Submission','Low Kick','Counter',
    'Seismic Toss','Strength','Absorb','Mega Drain','Leech Seed',
    'Growth','Razor Leaf','Solar Beam','Poison Powder','Stun Spore',
    'Sleep Powder','Petal Dance','String Shot','Dragon Rage','Fire Spin',
    'Thunder Shock','Thunderbolt','Thunder Wave','Thunder','Rock Throw',
    'Earthquake','Fissure','Dig','Toxic','Confusion','Psychic',
    'Hypnosis','Meditate','Agility','Quick Attack','Rage','Teleport',
    'Night Shade','Mimic','Screech','Double Team','Recover','Harden',
    'Minimize','Smokescreen','Confuse Ray','Withdraw','Defense Curl',
    'Barrier','Light Screen','Haze','Reflect','Focus Energy','Bide',
    'Metronome','Mirror Move','Self-Destruct','Egg Bomb','Lick','Smog',
    'Sludge','Bone Club','Fire Blast','Waterfall','Clamp','Swift',
    'Skull Bash','Spike Cannon','Constrict','Amnesia','Kinesis',
    'Soft-Boiled','High Jump Kick','Glare','Dream Eater','Poison Gas',
    'Barrage','Leech Life','Lovely Kiss','Sky Attack','Transform',
    'Bubble','Dizzy Punch','Spore','Flash','Psywave','Splash',
    'Acid Armor','Crabhammer','Explosion','Fury Swipes','Bonemerang',
    'Rest','Rock Slide','Hyper Fang','Sharpen','Conversion','Tri Attack',
    'Super Fang','Slash','Substitute','Struggle','Sketch','Triple Kick',
    'Thief','Spider Web','Mind Reader','Nightmare','Flame Wheel',
    'Snore','Curse','Flail','Conversion 2','Aeroblast','Cotton Spore',
    'Reversal','Spite','Powder Snow','Protect','Mach Punch','Scary Face',
    'Faint Attack','Sweet Kiss','Belly Drum','Sludge Bomb','Mud-Slap',
    'Octazooka','Spikes','Zap Cannon','Foresight','Destiny Bond',
    'Perish Song','Icy Wind','Detect','Bone Rush','Lock-On','Outrage',
    'Sandstorm','Giga Drain','Endure','Charm','Rollout','False Swipe',
    'Swagger','Milk Drink','Spark','Fury Cutter','Steel Wing','Mean Look',
    'Attract','Sleep Talk','Heal Bell','Return','Present','Frustration',
    'Safeguard','Pain Split','Sacred Fire','Magnitude','Dynamic Punch',
    'Megahorn','Dragon Breath','Baton Pass','Encore','Pursuit',
    'Rapid Spin','Sweet Scent','Iron Tail','Metal Claw','Vital Throw',
    'Morning Sun','Synthesis','Moonlight','Hidden Power','Cross Chop',
    'Twister','Rain Dance','Sunny Day','Crunch','Mirror Coat','Psych Up',
    'Extreme Speed','Ancient Power','Shadow Ball','Future Sight',
    'Rock Smash','Whirlpool','Beat Up','Fake Out','Uproar','Stockpile',
    'Spit Up','Swallow','Heat Wave','Hail','Torment','Flatter',
    'Will-O-Wisp','Memento','Facade','Focus Punch','Smelling Salts',
    'Follow Me','Nature Power','Charge','Taunt','Helping Hand','Trick',
    'Role Play','Wish','Assist','Ingrain','Superpower','Magic Coat',
    'Recycle','Revenge','Brick Break','Yawn','Knock Off','Endeavor',
    'Eruption','Skill Swap','Imprison','Refresh','Grudge','Snatch',
    'Secret Power','Dive','Arm Thrust','Camouflage','Tail Glow',
    'Luster Purge','Mist Ball','Feather Dance','Teeter Dance',
    'Blaze Kick','Mud Sport','Ice Ball','Needle Arm','Slack Off',
    'Hyper Voice','Poison Fang','Crush Claw','Blast Burn',
    'Hydro Cannon','Meteor Mash','Astonish','Weather Ball',
    'Aromatherapy','Fake Tears','Air Cutter','Overheat','Odor Sleuth',
    'Rock Tomb','Silver Wind','Metal Sound','Grass Whistle','Tickle',
    'Cosmic Power','Water Spout','Signal Beam','Shadow Punch',
    'Extrasensory','Sky Uppercut','Sand Tomb','Sheer Cold','Muddy Water',
    'Bullet Seed','Aerial Ace','Icicle Spear','Iron Defense','Block',
    'Howl','Dragon Claw','Frenzy Plant','Bulk Up','Bounce','Mud Shot',
    'Poison Tail','Covet','Volt Tackle','Magical Leaf','Water Sport',
    'Calm Mind','Leaf Blade','Dragon Dance','Rock Blast','Shock Wave',
    'Water Pulse','Doom Desire','Psycho Boost',
]

ITEMS = {0:'(none)',1:'Master Ball',2:'Ultra Ball',3:'Great Ball',4:'Poke Ball',
    5:'Safari Ball',6:'Net Ball',7:'Dive Ball',8:'Nest Ball',9:'Repeat Ball',
    10:'Timer Ball',11:'Luxury Ball',12:'Premier Ball',
    13:'Potion',14:'Antidote',15:'Burn Heal',16:'Ice Heal',17:'Awakening',
    18:'Parlyz Heal',19:'Full Restore',20:'Max Potion',21:'Hyper Potion',
    22:'Super Potion',23:'Full Heal',24:'Revive',25:'Max Revive',
    26:'Fresh Water',27:'Soda Pop',28:'Lemonade',29:'Moo Moo Milk',
    30:'Energy Powder',31:'Energy Root',32:'Heal Powder',33:'Revival Herb',
    34:'Ether',35:'Max Ether',36:'Elixir',37:'Max Elixir',
    38:'Lava Cookie',44:'Berry Juice',45:'Sacred Ash',
    63:'HP Up',64:'Protein',65:'Iron',66:'Carbos',67:'Calcium',
    68:'Rare Candy',69:'PP Up',70:'Zinc',71:'PP Max',
    73:'Guard Spec.',74:'Dire Hit',75:'X Attack',76:'X Defend',
    77:'X Speed',78:'X Accuracy',79:'X Special',80:'Poke Doll',81:'Fluffy Tail',
    83:'Super Repel',84:'Max Repel',85:'Escape Rope',86:'Repel',
    93:'Sun Stone',94:'Moon Stone',95:'Fire Stone',96:'Thunder Stone',
    97:'Water Stone',98:'Leaf Stone',
    106:'Lava Cookie',110:'Nugget',111:'Heart Scale',
    133:'Cheri Berry',134:'Chesto Berry',135:'Pecha Berry',136:'Rawst Berry',
    137:'Aspear Berry',138:'Leppa Berry',139:'Oran Berry',140:'Persim Berry',
    141:'Lum Berry',142:'Sitrus Berry',143:'Figy Berry',144:'Wiki Berry',
    145:'Mago Berry',146:'Aguav Berry',147:'Iapapa Berry',
    175:'Liechi Berry',176:'Ganlon Berry',177:'Salac Berry',
    178:'Petaya Berry',179:'Apicot Berry',
    183:'Bright Powder',184:'White Herb',185:'Macho Brace',186:'Exp. Share',
    187:'Quick Claw',188:'Soothe Bell',189:'Mental Herb',190:'Choice Band',
    191:"King's Rock",192:'Silver Powder',193:'Amulet Coin',194:'Cleanse Tag',
    195:'Soul Dew',196:'Deep Sea Tooth',197:'Deep Sea Scale',198:'Smoke Ball',
    199:'Everstone',200:'Focus Band',201:'Lucky Egg',202:'Scope Lens',
    203:'Metal Coat',204:'Leftovers',205:'Dragon Scale',206:'Light Ball',
    207:'Soft Sand',208:'Hard Stone',209:'Miracle Seed',210:'Black Glasses',
    211:'Black Belt',212:'Magnet',213:'Mystic Water',214:'Sharp Beak',
    215:'Poison Barb',216:'Never-Melt Ice',217:'Spell Tag',218:'Twisted Spoon',
    219:'Charcoal',220:'Dragon Fang',221:'Silk Scarf',222:'Up-Grade',
    223:'Shell Bell',224:'Sea Incense',225:'Lax Incense',226:'Lucky Punch',
    227:'Metal Powder',228:'Thick Club',229:'Stick',
    # Key Items (shared Gen 3)
    260:'Coin Case',261:'Itemfinder',262:'Old Rod',263:'Good Rod',264:'Super Rod',
    265:'S.S. Ticket',266:'Contest Pass',267:'Wailmer Pail',268:'Devon Goods',
    269:'Soot Sack',270:'Basement Key',271:'Acro Bike',272:'Pokeblock Case',
    273:'Letter',274:'Eon Ticket',275:'Red Orb',276:'Blue Orb',277:'Scanner',
    278:'Go-Goggles',279:'Meteorite',280:'Rm. 1 Key',281:'Rm. 2 Key',
    282:'Rm. 4 Key',283:'Rm. 6 Key',284:'Storage Key',285:'Root Fossil',
    286:'Claw Fossil',287:'Devon Scope',
    # TM01-TM50
    289:'TM01 Focus Punch',290:'TM02 Dragon Claw',291:'TM03 Water Pulse',
    292:'TM04 Calm Mind',293:'TM05 Roar',294:'TM06 Toxic',
    295:'TM07 Hail',296:'TM08 Bulk Up',297:'TM09 Bullet Seed',
    298:'TM10 Hidden Power',299:'TM11 Sunny Day',300:'TM12 Taunt',
    301:'TM13 Ice Beam',302:'TM14 Blizzard',303:'TM15 Hyper Beam',
    304:'TM16 Light Screen',305:'TM17 Protect',306:'TM18 Rain Dance',
    307:'TM19 Giga Drain',308:'TM20 Safeguard',309:'TM21 Frustration',
    310:'TM22 Solar Beam',311:'TM23 Iron Tail',312:'TM24 Thunderbolt',
    313:'TM25 Thunder',314:'TM26 Earthquake',315:'TM27 Return',
    316:'TM28 Dig',317:'TM29 Psychic',318:'TM30 Shadow Ball',
    319:'TM31 Brick Break',320:'TM32 Double Team',321:'TM33 Reflect',
    322:'TM34 Shock Wave',323:'TM35 Flamethrower',324:'TM36 Sludge Bomb',
    325:'TM37 Sandstorm',326:'TM38 Fire Blast',327:'TM39 Rock Tomb',
    328:'TM40 Aerial Ace',329:'TM41 Torment',330:'TM42 Facade',
    331:'TM43 Secret Power',332:'TM44 Rest',333:'TM45 Attract',
    334:'TM46 Thief',335:'TM47 Steel Wing',336:'TM48 Skill Swap',
    337:'TM49 Snatch',338:'TM50 Overheat',
    # HM01-HM08
    339:'HM01 Cut',340:'HM02 Fly',341:'HM03 Surf',342:'HM04 Strength',
    343:'HM05 Flash',344:'HM06 Rock Smash',345:'HM07 Waterfall',346:'HM08 Dive',
    # FRLG Key Items
    349:"Oak's Parcel",350:'Poke Flute',351:'Secret Key',352:'Bike Voucher',
    353:'Gold Teeth',354:'Old Amber',355:'Card Key',356:'Lift Key',
    357:'Helix Fossil',358:'Dome Fossil',359:'Silph Scope',
    360:'Bicycle',361:'Town Map',362:'Fame Checker',
    363:'VS Seeker',364:'TM Case',365:'Berry Pouch',366:'Teachy TV',
    367:'Tri-Pass',368:'Rainbow Pass',369:'Tea',
    370:'MysticTicket',371:'AuroraTicket',
    373:'Ruby',374:'Sapphire',
}

def get_section(data, slot_offset):
    sections = {}
    for i in range(NUM_SECTIONS):
        off = slot_offset + i * SECTION_SIZE
        sid = struct.unpack_from('<H', data, off + 0xFF4)[0]
        sections[sid] = data[off:off + SECTION_SIZE]
    return sections

def find_active_slot(data):
    VALID_SIG = 0x08012025
    # Check validity of each slot by reading signature from any section
    sig_a = struct.unpack_from('<I', data, 0x0FF8)[0]
    sig_b = struct.unpack_from('<I', data, SLOT_SIZE + 0x0FF8)[0]
    idx_a = struct.unpack_from('<I', data, 0x0FFC)[0]
    idx_b = struct.unpack_from('<I', data, SLOT_SIZE + 0x0FFC)[0]
    a_valid = sig_a == VALID_SIG
    b_valid = sig_b == VALID_SIG
    if a_valid and b_valid:
        return (0, idx_a) if idx_a >= idx_b else (SLOT_SIZE, idx_b)
    elif b_valid:
        return (SLOT_SIZE, idx_b)
    elif a_valid:
        return (0, idx_a)
    else:
        raise ValueError("No valid save slot found!")

def parse_pokemon(data, offset):
    pv = struct.unpack_from('<I', data, offset)[0]
    otid = struct.unpack_from('<I', data, offset + 4)[0]
    nickname = decode_str(data[offset+8:offset+18])
    ot_name = decode_str(data[offset+20:offset+27])

    key = pv ^ otid
    order = SUBSTRUCT_ORDER[pv % 24]
    ss = {}
    for si in range(4):
        slot = order[si]
        base = offset + 32 + slot * 12
        ss[si] = [struct.unpack_from('<I', data, base + w*4)[0] ^ key for w in range(3)]

    # Growth
    species = ss[0][0] & 0xFFFF
    held_item = (ss[0][0] >> 16) & 0xFFFF
    exp = ss[0][1]
    friendship = (ss[0][2] >> 8) & 0xFF

    # Attacks
    moves = [ss[1][0]&0xFFFF, (ss[1][0]>>16)&0xFFFF, ss[1][1]&0xFFFF, (ss[1][1]>>16)&0xFFFF]
    pp = [ss[1][2]&0xFF, (ss[1][2]>>8)&0xFF, (ss[1][2]>>16)&0xFF, (ss[1][2]>>24)&0xFF]

    # EVs
    evs = {'HP':ss[2][0]&0xFF, 'Atk':(ss[2][0]>>8)&0xFF, 'Def':(ss[2][0]>>16)&0xFF,
           'Spd':(ss[2][0]>>24)&0xFF, 'SpA':ss[2][1]&0xFF, 'SpD':(ss[2][1]>>8)&0xFF}

    # Misc
    misc_w0 = ss[3][0]
    met_location = (misc_w0 >> 8) & 0xFF
    met_level = (misc_w0 >> 16) & 0x7F
    ball = (misc_w0 >> 24) & 0xF

    iv_w = ss[3][1]
    ivs = {'HP':iv_w&0x1F, 'Atk':(iv_w>>5)&0x1F, 'Def':(iv_w>>10)&0x1F,
           'Spd':(iv_w>>15)&0x1F, 'SpA':(iv_w>>20)&0x1F, 'SpD':(iv_w>>25)&0x1F}
    is_egg = (iv_w >> 30) & 1
    ability_bit = (iv_w >> 31) & 1

    # Party stats (after 80-byte box portion)
    level = data[offset + 84]
    cur_hp = struct.unpack_from('<H', data, offset + 86)[0]
    max_hp = struct.unpack_from('<H', data, offset + 88)[0]
    atk = struct.unpack_from('<H', data, offset + 90)[0]
    dfn = struct.unpack_from('<H', data, offset + 92)[0]
    spd = struct.unpack_from('<H', data, offset + 94)[0]
    spa = struct.unpack_from('<H', data, offset + 96)[0]
    spd_stat = struct.unpack_from('<H', data, offset + 98)[0]

    nature_idx = pv % 25
    nature = NATURES[nature_idx]
    nmod = NATURE_MODS.get(nature, '(neutral)')

    sp_name = SPECIES[species] if species < len(SPECIES) else f'???({species})'
    mv_names = []
    for m, p in zip(moves, pp):
        if m == 0: continue
        mn = MOVES[m] if m < len(MOVES) else f'Move#{m}'
        mv_names.append(f'{mn} ({p}pp)')

    item_name = ITEMS.get(held_item, f'Item#{held_item}') if held_item else '(none)'

    return {
        'species': sp_name, 'species_id': species, 'nickname': nickname,
        'level': level, 'nature': nature, 'nature_mod': nmod,
        'item': item_name, 'moves': mv_names,
        'ivs': ivs, 'evs': evs, 'is_egg': is_egg, 'ability_slot': ability_bit,
        'stats': {'HP':f'{cur_hp}/{max_hp}','Atk':atk,'Def':dfn,'Spd':spd,'SpA':spa,'SpD':spd_stat},
        'friendship': friendship, 'exp': exp, 'ot': ot_name, 'pv': pv,
        'otid': otid, 'met_location': met_location, 'met_level': met_level,
    }

def parse_box_pokemon(data, offset):
    """Parse a box-format Pokemon (80 bytes, no party stats)."""
    pv = struct.unpack_from('<I', data, offset)[0]
    otid = struct.unpack_from('<I', data, offset + 4)[0]
    if pv == 0 and otid == 0:
        return None
    nickname = decode_str(data[offset+8:offset+18])
    ot_name = decode_str(data[offset+20:offset+27])

    key = pv ^ otid
    order = SUBSTRUCT_ORDER[pv % 24]
    ss = {}
    for si in range(4):
        slot = order[si]
        base = offset + 32 + slot * 12
        ss[si] = [struct.unpack_from('<I', data, base + w*4)[0] ^ key for w in range(3)]

    species = ss[0][0] & 0xFFFF
    held_item = (ss[0][0] >> 16) & 0xFFFF
    exp = ss[0][1]
    friendship = (ss[0][2] >> 8) & 0xFF

    moves = [ss[1][0]&0xFFFF, (ss[1][0]>>16)&0xFFFF, ss[1][1]&0xFFFF, (ss[1][1]>>16)&0xFFFF]

    evs = {'HP':ss[2][0]&0xFF, 'Atk':(ss[2][0]>>8)&0xFF, 'Def':(ss[2][0]>>16)&0xFF,
           'Spd':(ss[2][0]>>24)&0xFF, 'SpA':ss[2][1]&0xFF, 'SpD':(ss[2][1]>>8)&0xFF}

    misc_w0 = ss[3][0]
    met_location = (misc_w0 >> 8) & 0xFF
    met_level = (misc_w0 >> 16) & 0x7F

    iv_w = ss[3][1]
    ivs = {'HP':iv_w&0x1F, 'Atk':(iv_w>>5)&0x1F, 'Def':(iv_w>>10)&0x1F,
           'Spd':(iv_w>>15)&0x1F, 'SpA':(iv_w>>20)&0x1F, 'SpD':(iv_w>>25)&0x1F}
    is_egg = (iv_w >> 30) & 1
    ability_bit = (iv_w >> 31) & 1

    nature_idx = pv % 25
    nature = NATURES[nature_idx]
    nmod = NATURE_MODS.get(nature, '(neutral)')

    sp_name = SPECIES[species] if species < len(SPECIES) else f'???({species})'
    mv_names = []
    for m in moves:
        if m == 0: continue
        mv_names.append(MOVES[m] if m < len(MOVES) else f'Move#{m}')

    item_name = ITEMS.get(held_item, f'Item#{held_item}') if held_item else '(none)'

    return {
        'species': sp_name, 'species_id': species, 'nickname': nickname,
        'nature': nature, 'nature_mod': nmod, 'item': item_name,
        'moves': mv_names, 'ivs': ivs, 'evs': evs,
        'is_egg': is_egg, 'ability_slot': ability_bit,
        'friendship': friendship, 'exp': exp, 'ot': ot_name,
        'otid': otid, 'met_location': met_location, 'met_level': met_level,
    }

# ─── FRLG Security Key / Money / Badges / Bag Parsing ───────────────────────

FRLG_SECURITY_KEY_OFFSET = 0x0F20  # Section 0 (SaveBlock2)

# Money & coins in Section 1 (SaveBlock1)
FRLG_MONEY_OFFSET = 0x0290
FRLG_COINS_OFFSET = 0x0294

# Bag pockets in Section 1 (SaveBlock1): (offset, slot_count)
FRLG_BAG_POCKETS = {
    "Items":     (0x0310, 42),
    "Key Items": (0x03B8, 30),
    "Poke Balls":(0x0430, 13),
    "TM/HM":     (0x0464, 58),
    "Berries":   (0x054C, 43),
}

# Badges: event flags 0x820-0x827 in SaveBlock1
# Flags start at SaveBlock1 offset 0x0EE0
# Badge byte = 0x0EE0 + (0x820 // 8) = 0x0EE0 + 0x104 = 0x0FE4
# SaveBlock1 Section 1 holds bytes 0-3967 (0xF7F), so 0x0FE4 is in Section 2
# Section 2 offset = 0x0FE4 - 3968 = 0x0064
FRLG_BADGE_SECTION = 2
FRLG_BADGE_OFFSET = 0x0064

BADGE_NAMES = [
    "Boulder", "Cascade", "Thunder", "Rainbow",
    "Soul", "Marsh", "Volcano", "Earth",
]


def parse_security_key(sections):
    """Read FRLG security key from Section 0."""
    s0 = sections[0]
    return struct.unpack_from('<I', s0, FRLG_SECURITY_KEY_OFFSET)[0]


def parse_money(sections, security_key):
    """Read money from Section 1, decrypted with security key."""
    s1 = sections[1]
    encrypted = struct.unpack_from('<I', s1, FRLG_MONEY_OFFSET)[0]
    return encrypted ^ security_key


def parse_coins(sections, security_key):
    """Read Game Corner coins from Section 1."""
    s1 = sections[1]
    encrypted = struct.unpack_from('<H', s1, FRLG_COINS_OFFSET)[0]
    return encrypted ^ (security_key & 0xFFFF)


def parse_badges(sections):
    """Read badge flags. Returns (count, list_of_badge_names)."""
    s2 = sections[FRLG_BADGE_SECTION]
    badge_byte = s2[FRLG_BADGE_OFFSET]
    badges = []
    for i in range(8):
        if badge_byte & (1 << i):
            badges.append(BADGE_NAMES[i])
    return len(badges), badges


def parse_bag(sections, security_key):
    """Parse all bag pockets. Returns dict of pocket_name -> [(item_name, quantity), ...]."""
    s1 = sections[1]
    key16 = security_key & 0xFFFF
    bag = {}
    for pocket_name, (offset, slot_count) in FRLG_BAG_POCKETS.items():
        items = []
        for s in range(slot_count):
            slot_off = offset + s * 4
            item_id = struct.unpack_from('<H', s1, slot_off)[0]
            enc_qty = struct.unpack_from('<H', s1, slot_off + 2)[0]
            quantity = enc_qty ^ key16
            if item_id == 0 or quantity == 0:
                continue
            item_name = ITEMS.get(item_id, f'Item#{item_id}')
            items.append((item_name, quantity))
        bag[pocket_name] = items
    return bag
    with open(SAV_PATH, 'rb') as f:
        data = f.read()
    print(f"Save file: {len(data)} bytes")

    slot_off, save_idx = find_active_slot(data)
    print(f"Active slot: {'A' if slot_off==0 else 'B'} (save index {save_idx})")

    sections = get_section(data, slot_off)

    # Trainer Info (Section 0)
    s0 = sections[0]
    name = decode_str(s0[0:7])
    gender = 'Girl' if s0[8] == 1 else 'Boy'
    tid = struct.unpack_from('<H', s0, 0xA)[0]
    hours = struct.unpack_from('<H', s0, 0xE)[0]
    mins = s0[0x10]
    secs = s0[0x11]

    print(f"\n{'='*55}")
    print(f"  TRAINER: {name} ({gender}) | ID: {tid:05d}")
    print(f"  Play Time: {hours}:{mins:02d}:{secs:02d}")
    print(f"{'='*55}")

    # Party (Section 1)
    s1 = sections[1]
    party_count = struct.unpack_from('<I', s1, 0x34)[0]
    print(f"\n  PARTY ({party_count} Pokemon)")
    print(f"  {'-'*51}")

    for i in range(min(party_count, 6)):
        mon = parse_pokemon(s1, 0x38 + i * 100)
        if mon['is_egg']:
            print(f"\n  [{i+1}] EGG")
            continue
        iv = mon['ivs']
        ev = mon['evs']
        st = mon['stats']
        print(f"\n  [{i+1}] {mon['species']} \"{mon['nickname']}\" Lv.{mon['level']}")
        print(f"      Nature: {mon['nature']} {mon['nature_mod']}")
        print(f"      Item:   {mon['item']}")
        print(f"      Moves:  {' | '.join(mon['moves'])}")
        print(f"      Stats:  HP {st['HP']} | Atk {st['Atk']} | Def {st['Def']} | SpA {st['SpA']} | SpD {st['SpD']} | Spd {st['Spd']}")
        print(f"      IVs:    HP {iv['HP']:2d} | Atk {iv['Atk']:2d} | Def {iv['Def']:2d} | SpA {iv['SpA']:2d} | SpD {iv['SpD']:2d} | Spd {iv['Spd']:2d}")
        print(f"      EVs:    HP {ev['HP']:3d} | Atk {ev['Atk']:3d} | Def {ev['Def']:3d} | SpA {ev['SpA']:3d} | SpD {ev['SpD']:3d} | Spd {ev['Spd']:3d}")
        iv_total = sum(iv.values())
        ev_total = sum(ev.values())
        print(f"      IV Total: {iv_total}/186 | EV Total: {ev_total}/510")
        print(f"      Ability Slot: {mon['ability_slot']} | Friendship: {mon['friendship']}")

    # PC Boxes (Sections 5-13)
    print(f"\n{'='*55}")
    print(f"  PC BOX POKEMON")
    print(f"  {'-'*51}")

    # Build continuous PC buffer from sections 5-13
    # Section data sizes for PC sections
    pc_section_sizes = {5:3968, 6:3968, 7:3968, 8:3968, 9:3968, 10:3968, 11:3968, 12:3968, 13:2000}
    pc_buffer = bytearray()
    for sid in range(5, 14):
        if sid in sections:
            size = pc_section_sizes[sid]
            pc_buffer.extend(sections[sid][:size])

    # PC structure: 4 bytes current box, then 14 boxes × 30 mons × 80 bytes
    if len(pc_buffer) >= 4:
        current_box = struct.unpack_from('<I', pc_buffer, 0)[0]
        box_data_start = 4

        box_count = 0
        for box_num in range(14):
            box_mons = []
            for slot in range(30):
                mon_offset = box_data_start + (box_num * 30 + slot) * 80
                if mon_offset + 80 > len(pc_buffer):
                    break
                mon = parse_box_pokemon(pc_buffer, mon_offset)
                if mon and mon['species_id'] != 0 and not mon['is_egg']:
                    box_mons.append(mon)
                elif mon and mon['is_egg']:
                    box_mons.append({'species': 'EGG', 'nickname': 'EGG'})

            if box_mons:
                print(f"\n  Box {box_num + 1}:")
                for mon in box_mons:
                    if mon['species'] == 'EGG':
                        print(f"    - EGG")
                        continue
                    iv = mon['ivs']
                    mv = ', '.join(mon['moves'][:4]) if mon['moves'] else '(none)'
                    print(f"    - {mon['species']} \"{mon['nickname']}\" | {mon['nature']} {mon['nature_mod']} | IVs: {iv['HP']}/{iv['Atk']}/{iv['Def']}/{iv['SpA']}/{iv['SpD']}/{iv['Spd']} | Moves: {mv}")
                box_count += len(box_mons)

        if box_count == 0:
            print("\n  (No Pokemon in PC boxes)")

    print(f"\n{'='*55}")

if __name__ == '__main__':
    main()
