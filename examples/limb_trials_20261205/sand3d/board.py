import sand3d as s3d
# HS-BUS-A's bare board: 70 x 56 x 1.6 mm, four 3.2 mm mounting holes at (+-63, +-49) mm from its centre (KiCad: H1 103.5,103.5 ... H4 166.5,152.5 on a 100..170 x 100..156 board)
board = s3d.box("board", 70, 56, 1.6)
s3d.hole(board, 3.2, on=[(-31.5, -24.5), (31.5, -24.5), (-31.5, 24.5), (31.5, 24.5)])
s3d.export(board, "board.stl")
