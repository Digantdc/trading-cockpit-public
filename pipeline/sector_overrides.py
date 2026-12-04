"""Curated symbol -> GICS-11 overrides, and why they exist.

THE PROBLEM. universe.csv carries two taxonomies at once. Names that arrive
through an index-membership list bring REAL GICS sub-industries with them
("Interactive Media & Services", "Transaction & Payment Processing Services").
Everything else arrives through the TradingView scanner, whose own industry
taxonomy is coarser, and is converted to GICS-11 by one lookup table
(fetch_us_universe.INDUSTRY_GICS). 7,657 of 8,587 rows take that second path.

Several TV industries straddle two or three GICS sectors, and a lookup table has
to pick one. "Internet Software/Services" is the worst of them: under GICS it
splits across Communication Services (Reddit, Pinterest, Match, Baidu, Info
Edge), Consumer Discretionary (Eternal, MakeMyTrip), Financials (PB Fintech,
Motilal Oswal, CRISIL), Real Estate (Zillow) and Information Technology
(Check Point, Braze). The table maps all of them to Information Technology.

WHY IT IS NOT COSMETIC. India's Information Technology bucket held Eternal
(+190.5% revenue growth, $32.8B cap), Hitachi Energy India, APAR Industries,
PB Fintech, Motilal Oswal and CRISIL. The sector's median revenue growth read
+17.5% against 6-13% for the IT-services majors that actually are the sector.
Every within-sector percentile, every sector median and — once the leaderboard
is cap-weighted — every sector aggregate inherits that error. The Financials /
Real Estate masking of EV multiples also keys off this column, so a misfiled
broker renders EV/Sales and ROIC as though it were an operating company.

SCOPE, stated honestly. This table is NOT a full GICS licence. It covers:
  * every India name sitting in a TV industry that GICS splits (the India
    universe is 504 names, so full coverage there is feasible), and
  * every non-India name at or above ~$2B in the buckets where the split is
    real, plus the handful of very large names found by inspection, and
  * every US row filed as Industrials that looked wrong on the 2026-09-18
    screen, at ANY size — the sector medians are equal-weighted, so a $400m
    misfile moves them as much as a $40bn one (see US_AUDIT below).
Names outside that are left on the table's call. The leaderboard's top-
contributor column exists partly so a wrong bucket is visible rather than
silent.

CONVENTION. Values must be GICS-11 strings exactly as universe.csv writes them.
A symbol absent from this table keeps whatever the industry map decided.

SOLAR IS NOT A MISTAKE. Waaree, Premier Energies and Emmvee stay in Information
Technology: GICS files manufacturers of solar cells and modules under
Semiconductors & Semiconductor Equipment (the First Solar precedent), not under
Industrials.
"""

CD = "Consumer Discretionary"
CS = "Communication Services"
CST = "Consumer Staples"
FIN = "Financials"
HC = "Health Care"
IND = "Industrials"
IT = "Information Technology"
MAT = "Materials"
ENE = "Energy"
RE = "Real Estate"
UTL = "Utilities"

# ---------------------------------------------------------------- India ----
# Every India name whose TV industry lands in a bucket GICS splits was read one
# by one against its actual business. Only the ones that MOVE are listed.
INDIA = {
    # "Internet Software/Services" -> five different GICS sectors
    "ETERNAL.NS":    CD,    # Eternal (Zomato/Blinkit) — food delivery + quick commerce
    "NAUKRI.NS":     CS,    # Info Edge — Interactive Media & Services
    "CARTRADE.NS":   CS,    # CarTrade Tech — auto classifieds marketplace
    "POLICYBZR.NS":  FIN,   # PB Fintech — insurance/credit distribution
    "MOTILALOFS.NS": FIN,   # Motilal Oswal — broking, AMC, wealth
    "CRISIL.NS":     FIN,   # CRISIL — ratings and financial data (S&P Global sub)
    "ABSLAMC.NS":    FIN,   # Aditya Birla Sun Life AMC — asset manager
    "TBOTEK.NS":     CD,    # TBO Tek — travel distribution
    # "Electronic Equipment/Instruments" -> Industrials for the switchgear names
    "POWERINDIA.NS": IND,   # Hitachi Energy India — grid equipment
    "APARINDS.NS":   IND,   # APAR Industries — conductors, cables, lubricants
    "HONAUT.NS":     IND,   # Honeywell Automation India — process automation
    # "Information Technology Services" / "Electronic Production Equipment"
    "ZENTEC.NS":     IND,   # Zen Technologies — defence simulators
    "DATAPATTNS.NS": IND,   # Data Patterns — defence electronics
    # "Electronic Components"
    "HEG.NS":        IND,   # HEG — graphite electrodes for steel arc furnaces
    # "Packaged Software" that is not software
    "URBANCO.NS":    CD,    # Urban Company — home services marketplace
    "NAZARA.NS":     CS,    # Nazara — interactive home entertainment
    "AFFLE.NS":      CS,    # Affle — mobile advertising
    "PINELABS.NS":   FIN,   # Pine Labs — payments (GICS 2023 moved payments to Financials)
    "KFINTECH.NS":   FIN,   # KFin — registrar and transfer agent
    # "Information Technology Services" that is a registrar
    "CAMS.NS":       FIN,   # Computer Age Management Services — MF registrar
    # "Miscellaneous Commercial Services" that is IT services
    "LTTS.NS":       IT,    # L&T Technology Services — engineering R&D services
    "FSL.NS":        IT,    # Firstsource Solutions — BPM
    "ECLERX.NS":     IT,    # eClerx — data/analytics services
    "LATENTVIEW.NS": IT,    # Latent View Analytics
    "MAPMYINDIA.NS": IT,    # C.E. Info Systems — mapping software
    # "Miscellaneous Commercial Services" that is health care
    "SYNGENE.NS":    HC,    # Syngene — CRO/CDMO
    "SAILIFE.NS":    HC,    # SAI Life Sciences — CRDMO
    "CONCORDBIO.NS": HC,    # Concord Biotech — fermentation APIs
    "IKS.NS":        HC,    # Inventurus Knowledge Solutions — healthcare RCM
    "SAGILITY.NS":   HC,    # Sagility — healthcare payer/provider operations
    # "Miscellaneous Commercial Services" that is education
    "PWL.NS":        CD,    # PhysicsWallah — education services
    "CHOICEIN.NS":   FIN,   # Choice International — broking and advisory
    # "Wholesale Distributors" that is not distribution
    "AEGISLOG.NS":   ENE,   # Aegis Logistics — LPG/liquid terminals (midstream)
    "GMDCLTD.NS":    MAT,   # Gujarat Mineral Development — lignite and minerals
}

# ------------------------------------------------------- rest of the world --
# Names at or above roughly $2B in the buckets GICS genuinely splits, plus the
# very large names found by inspecting every $10B+ row on the TV taxonomy.
GLOBAL = {
    # Interactive media / entertainment filed as Information Technology
    "SPOT":    CS,   "TCEHY":  CS,   "NTES":   CS,   "BIDU":   CS,
    "RDDT":    CS,   "PINS":   CS,   "MTCH":   CS,   "TME":    CS,
    "1698.HK": CS,   "9899.HK": CS,  "ATHM":   CS,   "2518.HK": CS,
    "CARG":    CS,   "TRVG":   CS,   "GRND":   CS,   "RUM":    CS,
    "FWONA":   CS,   "FWONK":  CS,   "0136.HK": CS,  "RBLX":   CS,
    "ROKU":    CS,
    # Professional services / data filed as Information Technology or Financials
    "TRI":     IND,  "TRI.TO": IND,  "TRU":    IND,
    # Marketplaces that are not software
    "MMYT":    CD,   "STUB":   CD,   "GENI":   CD,
    "Z":       RE,   "ZG":     RE,   # Zillow — GICS moved it to Real Estate in 2023
    # Financials filed elsewhere
    "MRX":     FIN,  "WSE":    FIN,  "PAYP":   FIN,
    # Industrials filed as Information Technology
    "MSA":     IND,  "ESE":    IND,  "SXI":    IND,  "NXT":    IND,
    "ST":      IND,  "RAL":    IND,  "3969.HK": IND, "6845.T": IND,
    "1503.TW": IND,  "EQPT":   IND,  "RBA":    IND,  "RBA.TO": IND,
    "UNF":     IND,  "7618.HK": IND, "SUNB":   IND,  "UHAL":   IND,
    "UHAL-B":  IND,
    # Software / commerce
    "SHOP":    IT,   "SHOP.TO": IT,
    # Materials filed as Information Technology or Industrials
    "MTRN":    MAT,  "6988.T": MAT,  "3993.HK": MAT, "2600.HK": MAT,
    # Energy filed as Industrials
    "SUN":     ENE,
    # Health care filed as Industrials
    "MEDP":    HC,   "ICLR":   HC,   "2268.HK": HC,
}

# ------------------------------------- US "Industrials" audit, 2026-09-18 --
# A screen of every US row filed as Industrials turned up 218 suspects: all 38
# lines TradingView calls "Marine Shipping", plus every other TV industry that
# straddles a GICS boundary ("Miscellaneous Commercial Services", "Electrical
# Products", "Wholesale Distributors", "Industrial Machinery", "Metal
# Fabrication", "Commercial Printing/Forms", "Other Transportation").
#
# Each was checked against the classification GICS itself carries — S&P DJI
# constituent tables for S&P 400/600 members (sector AND sub-industry), and
# S&P Capital IQ's own assignment for names outside those indices. 144 were
# misfiled, 70 were already right, and 4 could not be resolved from a public
# source and were deliberately left alone: CHSCP (CHS Inc — member-owned, only
# the preferred trades), GRML (ex-biotech shell mid-pivot to mining), SMJF
# (flooring distributor: Distributors or Trading Companies?) and DSC (used-car
# dealer SaaS).
#
# The largest single group is oil and gas shipping. GICS reads crude, product
# and gas carriers as ENERGY (Oil & Gas Storage & Transportation explicitly
# names "oil and gas shipping companies"), and leaves only dry-bulk, container
# and barge operators in Marine Transportation. TradingView has one bucket for
# all of them, so the whole fleet landed in Industrials.
#
# Where the same company also trades in its home market, that line carries the
# same override — a company is never two sectors on two tapes.
US_AUDIT = {
    # Oil and gas shipping, and oilfield services. GICS files "oil and gas
    # shipping companies" under Oil & Gas Storage & Transportation and offshore
    # support / compression under Oil & Gas Equipment & Services; only dry-bulk,
    # container and barge operators stay in Marine Transportation (Industrials).
    "INSW":     ENE,  # International Seaways — crude and product tankers
    "FRO":      ENE,  # Frontline Plc — crude+product tankers
    "STNG":     ENE,  # Scorpio Tankers — product tankers
    "DHT":      ENE,  # DHT Holdings — VLCC crude tankers
    "TNK":      ENE,  # Teekay Tankers — crude+product tankers
    "TK":       ENE,  # Teekay Corporation — tanker holding company
    "NAT":      ENE,  # Nordic American Tankers — Suezmax crude tankers
    "ASC":      ENE,  # Ardmore Shipping — product+chemical tankers
    "TEN":      ENE,  # Tsakos Energy Navigation — crude+product tankers
    "TRMD":     ENE,  # TORM — product tankers
    "TRMD-A.CO":ENE,  # TORM — same company, home listing
    "HAFN":     ENE,  # Hafnia — product tankers
    "HAFNI.OL": ENE,  # Hafnia — same company, home listing
    "ECO":      ENE,  # Okeanis Eco Tankers — crude tankers
    "CMBT":     ENE,  # CMB.TECH — diversified fleet, still filed Energy
    "SFL":      ENE,  # SFL Corporation — diversified lessor, still filed Energy
    "KNOP":     ENE,  # KNOT Offshore Partners — shuttle tankers
    "FLNG":     ENE,  # FLEX LNG — LNG carriers
    "LPG":      ENE,  # Dorian LPG — LPG carriers
    "BWLP":     ENE,  # BW LPG — LPG carriers
    "BWLPG.OL": ENE,  # BW LPG — same company, home listing
    "NVGS":     ENE,  # Navigator Holdings — liquefied gas carriers
    "GASS":     ENE,  # StealthGas — LPG carriers
    "TDW":      ENE,  # Tidewater — offshore support vessels
    "HOS":      ENE,  # Hornbeck Offshore Services — offshore supply vessels
    "OII":      ENE,  # Oceaneering International — subsea/ROV services
    "VTOL":     ENE,  # Bristow Group — offshore helicopter services
    "EFXT":     ENE,  # Enerflex — gas compression/processing
    "EFX.TO":   ENE,  # Enerflex — same company, home listing
    "NGS":      ENE,  # Natural Gas Services Group — gas compression rental
    "NUAI":     ENE,  # New Era Energy & Digital — legacy helium/E&P assignment, renamed 2025
    "SUNC":     ENE,  # SunocoCorp — fuel distribution/terminals
    "WKC":      ENE,  # World Kinect — global fuel marketing
    "GLP":      ENE,  # Global Partners — wholesale/retail fuel
    "CAPL":     ENE,  # CrossAmerica Partners — wholesale motor fuel
    # Payments and consumer credit. Transaction & Payment Processing Services
    # left Information Technology in the March 2023 GICS revision.
    "EEFT":     FIN,  # Euronet Worldwide — payments, ATM and money transfer
    "FOUR":     FIN,  # Shift4 Payments — merchant payment processing
    "EVTC":     FIN,  # EVERTEC — payment processing, Latin America
    "RELY":     FIN,  # Remitly Global — cross-border remittance
    "WEX":      FIN,  # WEX — fleet-card/B2B payments
    "KLAR":     FIN,  # Klarna Group Plc — BNPL lender/digital bank
    "PAY":      FIN,  # Paymentus Holdings — bill-payment platform
    "PAGS":     FIN,  # PagSeguro Digital — merchant acquiring Brazil
    "PAYO":     FIN,  # Payoneer Global — cross-border payouts
    "STNE":     FIN,  # StoneCo — merchant payments Brazil
    "FLYW":     FIN,  # Flywire — vertical payment enablement
    "MQ":       FIN,  # Marqeta — card issuing platform
    "KPLT":     FIN,  # Katapult Holdings — lease-to-own lender
    "PAYS":     FIN,  # Paysign — prepaid card programs
    "IMXI":     FIN,  # International Money Expre… — remittances
    "RPAY":     FIN,  # Repay Holdings — B2B payment processing
    "BKKT":     FIN,  # Bakkt — crypto custody/trading platform
    "PSFE":     FIN,  # Paysafe — payments processor
    "PRAA":     FIN,  # PRA Group — distressed debt purchaser
    "OWLS":     FIN,  # OBOOK Holdings — blockchain payments platform
    "CASS":     FIN,  # Cass Information Systems — freight invoice/payment processing
    "ACTG":     FIN,  # Acacia Research — diversified holding company
    "INV":      FIN,  # Innventure — incubates/funds operating companies
    "PICS":     FIN,  # PicS — Brazilian digital wallet
    # Consumer Discretionary — autos and components, leisure products, home
    # furnishings, distributors, education and other consumer services.
    "BC":       CD,   # Brunswick — boats and marine engines
    "BWA":      CD,   # BorgWarner — auto components
    "LOPE":     CD,   # Grand Canyon Education — university education services
    "ADT":      CD,   # ADT — consumer security monitoring
    "BFAM":     CD,   # Bright Horizons Family So… — child care and early education
    "IBP":      CD,   # Installed Building Produc… — insulation installation
    "SERV":     CD,   # Serve Robotics — delivery robots, filed under restaurants
    "APC":      CD,   # ARKO Petroleum — fuel wholesaler, filed automotive retail
    "MATW":     CD,   # Matthews International — memorialization products/services
    "GCT":      CD,   # GigaCloud Technology — B2B furniture e-commerce marketplace
    "TAL":      CD,   # TAL Education — China tutoring
    "LAUR":     CD,   # Laureate Education — universities Latin America
    "MH":       CD,   # McGraw Hill — education publisher/edtech
    "COUR":     CD,   # Coursera — online course platform
    "UTI":      CD,   # Universal Technical Insti… — trade schools
    "LINC":     CD,   # Lincoln Educational Servi… — technical training schools
    "GOTU":     CD,   # Gaotu Techedu — China tutoring/vocational
    "MHK":      CD,   # Mohawk Industries — flooring manufacturer
    "POOL":     CD,   # Pool — pool supplies distributor
    "DOO":      CD,   # BRP — powersports vehicles
    "DOO.TO":   CD,   # BRP — same company, home listing
    "YETI":     CD,   # YETI Holdings — coolers/drinkware
    "SWBI":     CD,   # Smith & Wesson Brands — firearms
    "SWIM":     CD,   # Latham Group — residential pools
    "CRCT":     CD,   # Cricut — crafting cutting machines
    "NWL":      CD,   # Newell Brands — branded housewares
    "LCII":     CD,   # LCI Industries — RV components
    "QS":       CD,   # QuantumScape — solid-state EV batteries
    "SLDP":     CD,   # Solid Power — solid-state EV batteries
    "VGNT":     CD,   # Versigent — Aptiv electrical-architecture spin-off
    # Information Technology — semiconductors and semiconductor equipment (the
    # First Solar / Enphase precedent covers solar), electronic equipment and
    # instruments, electronic components, software and IT services.
    "BDC":      IT,   # Belden — cable and connectivity components
    "CXT":      IT,   # Crane NXT — currency and payment hardware
    "ACLS":     IT,   # Axcelis Technologies — ion-implant semiconductor equipment
    "BMI":      IT,   # Badger Meter — flow measurement instruments
    "ENPH":     IT,   # Enphase Energy — solar microinverters
    "ICHR":     IT,   # Ichor Holdings — semiconductor equipment subsystems
    "HUBC":     IT,   # Hub Cyber Security — cybersecurity IT services
    "TDTH":     IT,   # Trident Digital Tech Hold… — IT consulting Singapore
    "SEDG":     IT,   # SolarEdge Technologies — solar inverters
    "TE":       IT,   # T1 Energy — solar cell and module maker
    "POET":     IT,   # POET Technologies — photonic chips
    "UCTT":     IT,   # Ultra Clean Holdings — chip-equipment subsystems
    "SKYT":     IT,   # SkyWater Technology — semiconductor foundry
    "ASYS":     IT,   # Amtech Systems — semi capital equipment
    "ALMU":     IT,   # Aeluma — photonic semiconductors
    "TRT":      IT,   # Trio-Tech International — semi test equipment/services
    "VNT":      IT,   # Vontier — vehicle diagnostics/fuel dispensers
    "OSIS":     IT,   # OSI Systems — security screening electronics
    "MIR":      IT,   # Mirion Technologies — radiation detection instruments
    "NSSC":     IT,   # NAPCO Security Technologi… — electronic security equipment
    "DAKT":     IT,   # Daktronics — LED displays
    "KODK":     IT,   # Eastman Kodak — print systems + imaging, filed US Tech
    "BTBT":     IT,   # Bit Digital — legacy software tag, ETH/AI infrastructure now
    "GPGI":     IT,   # GPGI (ex-CompoSecure) — legacy CompoSecure card-technology tag
    # Health Care — biotech and pharma, CRO/CDMO and life-science services,
    # providers and benefit managers.
    "AMN":      HC,   # AMN Healthcare Services — healthcare staffing
    "FTRE":     HC,   # Fortrea Holdings — CRO
    "PGNY":     HC,   # Progyny — fertility benefits manager
    "ANL":      HC,   # Adlai Nortye — clinical-stage oncology
    "SLN":      HC,   # Silence Therapeutics — clinical-stage siRNA
    "OABI":     HC,   # OmniAb — antibody discovery platform
    "OCS":      HC,   # Oculis Holding — clinical-stage ophthalmics
    "EVO":      HC,   # Evotec — drug discovery CRO
    "EVT.DE":   HC,   # Evotec — same company, home listing
    "TECX":     HC,   # Tectonic Therapeutic — clinical-stage biologics
    "EVH":      HC,   # Evolent Health — specialty care management
    "SBC":      HC,   # SBC Medical Group Holding… — cosmetic clinic franchisor
    "CYRX":     HC,   # CryoPort — cell/gene therapy cold chain
    # Communication Services — recorded music, advertising and interactive media.
    "WMG":      CS,   # Warner Music Group — recorded music major
    "STGW":     CS,   # Stagwell — advertising/marketing group
    "RSVR":     CS,   # Reservoir Media — music publisher
    "HUYA":     CS,   # HUYA — game live-streaming
    "GAME":     CS,   # GameSquare Holdings — esports media
    "BUUU":     CS,   # BUUU Group — events and stage production
    "UNIT":     CS,   # Uniti Group — de-REITed fiber/ILEC operator
    "IHS":      CS,   # IHS Holding — African telecom towers, non-REIT
    # Consumer Staples — tobacco, food distribution and food retail.
    "PFGC":     CST,  # Performance Food Group — foodservice distribution
    "ANDE":     CST,  # Andersons — agricultural trading and processing
    "UVV":      CST,  # Universal — leaf tobacco merchant
    "CART":     CST,  # Maplebear — grocery delivery platform
    "RLX":      CST,  # RLX Technology — e-vapour maker
    "AIIR":     CST,  # AIR Global — hookah molasses/vape devices
    # Materials — steel, rare earths, recycled resin, plastic containers.
    "USAR":     MAT,  # USA Rare Earth — rare-earth mining/magnets
    "EMAT":     MAT,  # Evolution Metals & Techno… — rare-earth magnet recycling
    "ASTL":     MAT,  # Algoma Steel Group — integrated steelmaker
    "ASTL.TO":  MAT,  # Algoma Steel Group — same company, home listing
    "PCT":      MAT,  # PureCycle Technologies — recycled polypropylene resin
    "MYE":      MAT,  # Myers Industries — plastic containers/packaging
    # Utilities — gas distribution, propane included, and power generation.
    "OKLO":     UTL,  # Oklo — sells power from own microreactors
    "SPH":      UTL,  # Suburban Propane Partners — retail propane distribution
    "UGI":      UTL,  # UGI — propane + regulated gas utility
    # Real Estate — land ownership and brokerage.
    "LB":       RE,   # LandBridge — land owner, royalties/easements
    "REAX":     RE,   # Real Brokerage — residential brokerage
}

OVERRIDES = {**INDIA, **GLOBAL, **US_AUDIT}

# Sanity: every value must be a GICS-11 string.
GICS11 = {CD, CS, CST, FIN, HC, IND, IT, MAT, ENE, RE, UTL}
_bad = {k: v for k, v in OVERRIDES.items() if v not in GICS11}
if _bad:                                        # pragma: no cover
    raise SystemExit(f"sector_overrides: non-GICS-11 values {_bad}")


def sector_for(symbol, current):
    """The sector this symbol should carry. `current` is returned unchanged
    when there is no override — ETFs included, which keep their own bucket."""
    if current == "ETF":
        return current
    return OVERRIDES.get(symbol, current)
