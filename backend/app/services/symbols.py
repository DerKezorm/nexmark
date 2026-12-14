"""The symbols a list can carry (MARK-2, finding T9), in the order the picker shows them: the catalogue of the ui kit
(``frontend/src/vendor/nexui/symbolCatalogue.ts``), stored as lucide names (``shopping-cart``, ``plane``), as nexnotes
stores the symbols of its folders. A test compares the two lists; after a new ui kit, copy the names again."""

from __future__ import annotations

SYMBOLS: tuple[str, ...] = (
    "list", "list-checks", "circle-check", "star", "heart", "bookmark", "flag", "bell", "inbox", "folder",
    "archive", "archive-x", "tag", "pin", "lightbulb", "lock", "key-round", "key", "search", "funnel", "target",
    "sparkles", "zap", "infinity", "puzzle", "gem", "crown", "shield", "link", "paperclip", "trash-2", "recycle",
    "info", "circle-help", "triangle-alert", "download", "upload", "send", "calendar-check", "house", "sofa",
    "bed-double", "bath", "shower-head", "toilet", "washing-machine", "refrigerator", "lamp", "spray-can", "hammer",
    "wrench", "paintbrush", "plug", "thermometer", "flame", "door-open", "package", "mail", "shirt", "scissors",
    "armchair", "fan", "blinds", "heater", "air-vent", "warehouse", "shopping-cart", "shopping-basket",
    "shopping-bag", "store", "receipt", "barcode", "truck", "chef-hat", "utensils", "coffee", "cooking-pot",
    "carrot", "apple", "fish", "wine", "beer", "cup-soda", "glass-water", "popcorn", "microwave", "briefcase",
    "layout-dashboard", "building-2", "file-text", "clipboard", "pen", "notebook-pen", "notepad-text", "printer",
    "chart-column", "chart-pie", "phone", "message-circle", "megaphone", "signature", "id-card", "landmark",
    "calculator", "presentation", "kanban", "scale", "graduation-cap", "book", "library-big", "backpack",
    "pencil-ruler", "brain", "languages", "flask-conical", "test-tube-diagonal", "atom", "glasses", "binoculars",
    "notebook", "book-open", "book-dashed", "users", "user", "users-round", "baby", "smile", "contact", "hand",
    "thumbs-up", "user-plus", "pill", "stethoscope", "hospital", "syringe", "heart-pulse", "bandage", "eye", "ear",
    "activity", "dumbbell", "footprints", "bike", "volleyball", "trophy", "medal", "mountain", "tent", "goal",
    "music", "headphones", "guitar", "mic", "gamepad-2", "dices", "film", "play", "tv", "ticket", "camera", "image",
    "palette", "drama", "newspaper", "clapperboard", "piano", "disc-3", "car", "plane", "train-front", "bus",
    "ship", "sailboat", "fuel", "square-parking", "map", "map-pin", "compass", "luggage", "globe", "tree-palm",
    "route", "tram-front", "car-taxi-front", "plug-zap", "signpost", "hotel", "leaf", "tree-pine", "flower", "sun",
    "moon", "cloud", "cloud-rain", "snowflake", "wind", "umbrella", "droplet", "earth", "rainbow", "waves", "bug",
    "sunrise", "sunset", "cloud-sun", "cloud-lightning", "tornado", "paw-print", "dog", "cat", "bird", "rabbit",
    "turtle", "laptop", "monitor", "smartphone", "tablet", "watch", "keyboard", "mouse", "wifi", "server", "cpu",
    "battery-full", "code", "code-xml", "terminal", "database", "database-backup", "settings", "speaker", "qr-code",
    "scan", "radio", "router", "network", "hard-drive", "git-branch", "banknote", "credit-card", "wallet", "euro",
    "trending-up", "percent", "dollar-sign", "bitcoin", "trending-down", "calendar", "clock", "alarm-clock",
    "timer", "hourglass", "history", "repeat", "cake", "party-popper", "gift", "circle", "square", "triangle",
    "hexagon", "plus", "hash", "at-sign", "pentagon", "octagon", "arrow-right", "arrow-up", "refresh-cw", "x",
    "minus", "equal",
)
