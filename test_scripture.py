from scripture import Bible, Detector

B = Bible()
def run(*chunks):
    d = Detector(B); return [r for c in chunks for r in d.feed(c)]
P="Psalms"
CASES = [
 (["Turn with me to John 3:16."], [("John",3,16,16)]),
 (["John chapter three verse sixteen"], [("John",3,16,16)]),
 (["John three sixteen says"], [("John",3,16,16)]),
 (["Romans eight twenty-eight"], [("Romans",8,28,28)]),
 (["First Corinthians 13, verses 4 to 7"], [("1 Corinthians",13,4,7)]),
 (["1 Corinthians 13:4-7"], [("1 Corinthians",13,4,7)]),
 (["1st John chapter 1 verse 9"], [("1 John",1,9,9)]),
 (["Second Timothy chapter one and verse seven"], [("2 Timothy",1,7,7)]),
 (["Psalm one hundred and nineteen verse one hundred and five"], [(P,119,105,105)]),
 (["the book of Romans chapter 8", "and from verse 28"], [("Romans",8,28,28)]),
 (["open to Philippians chapter 4", "verse 13"], [("Philippians",4,13,13)]),
 (["Ephesians 2", "8"], [("Ephesians",2,8,8)]),
 (["John 3:16", "now look at verse 17"], [("John",3,16,16),("John",3,17,17)]),
 (["verse 17 of it", "Romans 8:28", "amen"], [("Romans",8,28,28)]),
 (["John 3:16 and Romans 5:8"], [("John",3,16,16),("Romans",5,8,8)]),
 (["John 3:16 and 1 John 4:8"], [("John",3,16,16),("1 John",4,8,8)]),
 (["John 3:16", "yes John 3:16", "I said John 3 verse 16"], [("John",3,16,16)]),
 (["Jude 24"], [("Jude",1,24,24)]),
 (["John 45:99"], []),
 (["Mark came with three friends and John had two jobs"], []),
 (["The Lord is my shepherd I shall not want he maketh me to lie down"], [(P,23,1,1)]),
 (["For God so loved the world that he gave", "his only begotten son that whosoever believes"], [("John",3,16,16)]),
 (["no weapon that is formed against you shall prosper, every tongue that shall rise against thee"], [("Isaiah",54,17,17)]),
 (["Brothers and sisters I want to thank God for this morning, it is good to be in the house of the Lord. "
   "Somebody say amen. God is going to do something new in your life this week, and you will see the hand of the Lord."], []),
 (["When I was a young man my father used to tell me that the Lord will provide, and I did not believe him until the day we had no food in the house"], []),
]
bad = 0
def check(name, runner, cases):
    global bad
    for c, want in cases:
        got = runner(*c)
        if got != want: bad += 1; print("FAIL", name, c, "\n  got ", got, "\n  want", want)

from meaning import Meaning
M = Meaning(B)
def run_m(*chunks):
    d = Detector(B, meaning=M); return [r for c in chunks for r in d.feed(c)]
MEANING = [
 (["Children listen to your parent"], [("Ephesians",6,1,1)]),
 (["Children, listen to your parents.", "Children you must obey your parents."], [("Ephesians",6,1,1)]),
 (["If God is on our side", "nobody can stand against us"], [("Romans",8,31,31)]),
 (["Good morning church. Stop worrying and take everything to God in prayer. Amen."], [("Philippians",4,6,6)]),
 (["Give the Lord thanks.", "For he is good.", "Let's worship the Lord for He is good."], [("Psalms",136,1,1)]),
 (["Children listen to your parent.", "Nothing is impossible with God."], [("Ephesians",6,1,1), ("Luke",1,37,37)]),
 (["He may be in the fire today, but no weapon that is formed against each oppressor."], [("Isaiah",54,17,17)]),
 (["Revelation 5 verse 1", "And I saw a strong angel proclaiming with a loud voice", "Behold, a lion on the top of Judah, the root of David"],
  [("Revelation",5,1,1), ("Revelation",5,2,2), ("Revelation",5,5,5)]),
 (["Leviticus 25 verse 23", "The next verse."], [("Leviticus",25,23,23), ("Leviticus",25,24,24)]),
 (["Leviticus 25 verse 23", "In these verses, two cases are mentioned"], [("Leviticus",25,23,23)]),
 (["Please switch off your mobile phones before we start"], []),
]
check("exact", run, CASES)
check("exact cases with meaning on", run_m, CASES)
check("meaning", run_m, MEANING)
print("all passed" if not bad else f"{bad} failed")
