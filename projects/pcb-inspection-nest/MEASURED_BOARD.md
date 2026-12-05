# Inspection fixture for a measured rectangular PCB

Describe the board width and depth, the horizontal and vertical distances between mounting-hole centers, and the diameter of the four holes. The study assumes the holes are equal in diameter and form a rectangle centered on a bare 1.6 mm thick board. The default board-to-carrier clearance is 6 mm. Specify another clearance to change the height of all four supports.

For example, type `Make a PCB inspection nest for a 68 x 42 mm board with four 3 mm holes on a centered 56 x 30 mm pattern and 7 mm underside clearance.` A follow-up can say `Change the underside clearance to 10 mm.` These two sentence patterns work locally with the measurements you supply. Other phrasing uses the configured HS text provider.

The fixture uses one reusable 120 × 76 mm keyed dock and one board-specific carrier. Open `exports/assembly.step` for the seated arrangement and `exports/device_render.png` for the exploded view. Each fixture part also has its own STEP and STL file. The green solid represents the board dimensions supplied by the user.

The digital check reopens the exports, measures clearance, checks the seating surfaces and tests reverse insertion of the carrier. The model covers a bare board under gravity during horizontal visual inspection. Component and cable keep-outs, physical tolerances, material choice and ESD suitability need separate evidence.
