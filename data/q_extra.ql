[out:json][timeout:600];
(
  node["natural"="tree"](13.02,80.22,13.10,80.30);
  way["natural"="tree_row"](13.02,80.22,13.10,80.30);
  way["highway"~"^(footway|path|cycleway|steps|track)$"](13.02,80.22,13.10,80.30);
  way["amenity"="parking"](13.02,80.22,13.10,80.30);
  way["leisure"="swimming_pool"](13.02,80.22,13.10,80.30);
  way["landuse"~"^(residential|commercial|retail|industrial|railway|military|religious|construction|brownfield|port)$"](13.02,80.22,13.10,80.30);
  relation["landuse"~"^(residential|commercial|retail|industrial|railway|military|religious|port)$"](13.02,80.22,13.10,80.30);
  way["amenity"="place_of_worship"](13.02,80.22,13.10,80.30);
  relation["amenity"="place_of_worship"](13.02,80.22,13.10,80.30);
  node["place"~"^(suburb|neighbourhood|quarter)$"](13.02,80.22,13.10,80.30);
  node["man_made"~"^(lighthouse|water_tower|tower)$"](13.02,80.22,13.10,80.30);
  way["barrier"="wall"](13.02,80.22,13.10,80.30);
);
out geom;
