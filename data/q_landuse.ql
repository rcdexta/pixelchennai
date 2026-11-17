[out:json][timeout:600];
(
  way["natural"="water"](13.02,80.22,13.10,80.30);
  relation["natural"="water"](13.02,80.22,13.10,80.30);
  way["waterway"="riverbank"](13.02,80.22,13.10,80.30);
  relation["waterway"="riverbank"](13.02,80.22,13.10,80.30);
  way["water"](13.02,80.22,13.10,80.30);
  way["landuse"~"^(grass|recreation_ground|cemetery|forest|village_green|meadow)$"](13.02,80.22,13.10,80.30);
  way["leisure"~"^(park|garden|pitch|golf_course|stadium|playground|sports_centre)$"](13.02,80.22,13.10,80.30);
  relation["leisure"~"^(park|garden|golf_course|stadium)$"](13.02,80.22,13.10,80.30);
  way["natural"~"^(beach|sand|wood|scrub|wetland)$"](13.02,80.22,13.10,80.30);
  way["amenity"~"^(school|university|college|hospital)$"](13.02,80.22,13.10,80.30);
  way["railway"~"^(rail|light_rail|subway)$"](13.02,80.22,13.10,80.30);
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary|residential|unclassified|living_street|service|pedestrian|motorway_link|trunk_link|primary_link|secondary_link)$"](13.02,80.22,13.10,80.30);
  way["natural"="coastline"](13.00,80.20,13.12,80.32);
);
out geom;
