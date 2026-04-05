"""Abstract base class for save file parsers."""
from abc import ABC, abstractmethod


class SaveParser(ABC):
    """Interface that all game-specific save parsers must implement.
    
    Subclass this for each save format (gen3, gen4, gen5, rpgmaker, etc.)
    """

    @abstractmethod
    def read_save(self, sav_path):
        """Read and parse the save file.
        
        Returns a dict with standardized keys:
            trainer: str
            gender: str
            tid: int
            player_otid: int
            playtime: str
            money: int
            coins: int (if applicable)
            badges: int
            badge_list: list[str]
            bag: dict[str, list[tuple[str, int]]]
            party: list[dict]
            pc: list[dict]
        """
        ...
