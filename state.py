from enum import Enum, auto

class StationState(Enum):
    FULL = auto()   
    AVAILABLE = auto()  

class PersonState(Enum):
    IDLE_UNSPAWNED = auto()
    WALKING_TO_ORIGIN = auto()   
    WAITING_AT_STATION = auto()             
    RIDING = auto()        
    REROUTING_RIDING = auto()
    SATISFIED = auto()      
    BALKED = auto()   
    BALKED_FULL_DOCK = auto()  


