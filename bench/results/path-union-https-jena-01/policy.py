"""The complete two-line budget change from the original public Jena controls."""

CONTEXT = "cf99a9805fa6298ae879792e88f4ade257dfcfc3c90b8961966f6049c43e90a7"
DRIVER = "3e69807d1a779d2e7d724c9482eac03d5b3c7eb7c95882f4b99c3c39ce7cb42a"
JAVA = "004500b8f75346e2c1dea6e6c096ca75cb6a298f79dfb182ca858d2127e6deee"
STDERR = "2c58b87a0350a39bb1c3b5f4891defeeb9a785e84aa11a466dc9ddb21253bf58"
KIT = "4cb639c113c78ffc41a87e87b897a8b8a0ee311a9ad2d9b79c0130c48f61e881"
EXIT = 0


def change(java, driver):
    return (java.replace(b".timeout(60, TimeUnit.SECONDS)", b".timeout(14400, TimeUnit.SECONDS)"),
            driver.replace(b"timeout=120+90*len(cases)", b"timeout=300+14460*len(cases)"))
