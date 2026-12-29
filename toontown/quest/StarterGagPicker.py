from math import cos, pi, sin

from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton, DirectFrame, DirectLabel
from panda3d.core import Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter
from toontown.toonbase import ToontownBattleGlobals as Gags
from toontown.toonbase import ToontownGlobals


INK = (0.30, 0.25, 0.20, 1)


def rounded_panel(parent, half_width, half_height, radius, color):
    data = GeomVertexData('starter-panel', GeomVertexFormat.getV3(), Geom.UHStatic)
    points = GeomVertexWriter(data, 'vertex')
    points.addData3(0, 0, 0)
    steps = 12
    corners = ((1, 1), (-1, 1), (-1, -1), (1, -1))
    for corner, (sx, sz) in enumerate(corners):
        for step in range(steps + 1):
            angle = (corner + step / steps) * pi / 2
            points.addData3(sx * (half_width - radius) + radius * cos(angle), 0,
                            sz * (half_height - radius) + radius * sin(angle))
    triangles = GeomTriangles(Geom.UHStatic)
    count = len(corners) * (steps + 1)
    for i in range(count):
        triangles.addVertices(0, i + 1, (i + 1) % count + 1)
    geom = Geom(data)
    geom.addPrimitive(triangles)
    node = GeomNode('starter-panel')
    node.addGeom(geom)
    parent.attachNewNode(node).setColor(*color)


class StarterGagPicker(DirectFrame):
    def __init__(self, on_confirm):
        self.tracks = range(Gags.NUM_GAG_TRACKS)
        book = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        icons = loader.loadModel('phase_3.5/models/gui/inventory_icons')
        button_art = loader.loadModel('phase_3/models/gui/quit_button')
        super().__init__(parent=aspect2d, relief=None)
        self.initialiseoptions(StarterGagPicker)
        self.setBin('gui-popup', 100)
        self.setDepthTest(False)
        self.setDepthWrite(False)
        rounded_panel(self, 0.775, 0.65, 0.07, (0.82, 0.12, 0.10, 1))
        rounded_panel(self, 0.762, 0.637, 0.057, (1, 1, 1, 1))
        self.on_confirm = on_confirm
        self.selected = []
        self.track_buttons = []
        self.track_marks = []
        font = ToontownGlobals.getToonFont()
        DirectLabel(parent=self, relief=None, text='STARTER GAGS',
                    text_font=ToontownGlobals.getMillieFont(), text_fg=INK,
                    text_scale=0.085, pos=(0, 0, 0.52))
        self.selection_count = DirectLabel(parent=self, relief=None, text='', textMayChange=1,
                                           text_font=font, text_fg=INK,
                                           text_scale=0.055, pos=(0, 0, 0.40))
        tile = book.find('**/questPictureFrame')
        for slot, track in enumerate(self.tracks):
            row, col = divmod(slot, 4)
            row_size = min(4, len(self.tracks) - row * 4)
            x = (col - (row_size - 1) / 2) * 0.29
            button = DirectButton(parent=self, relief=None,
                                  frameSize=(-0.125, 0.125, -0.12, 0.13),
                                  image=tile, image_scale=0.166, image_pos=(0, 0, 0.034),
                                  geom=icons.find('**/' + Gags.AvPropsNew[track][0]),
                                  geom_scale=0.83, geom_pos=(0, 0, 0.034),
                                  text=Gags.Tracks[track].capitalize(), text_scale=0.050,
                                  text_font=font, text_fg=INK, text_pos=(0, -0.103),
                                  pos=(x, 0, 0.235 - 0.274 * row),
                                  command=self.toggle, extraArgs=[track])
            self.track_buttons.append(button)
            self.track_marks.append(DirectLabel(parent=button, relief=None, text='Picked',
                                                 text_font=font, text_scale=0.029,
                                                 text_fg=(0.16, 0.32, 0.11, 1),
                                                 text_bg=(0.98, 0.94, 0.71, 1),
                                                 pos=(0, 0, -0.046)))
        DirectLabel(parent=self, relief=None,
                    text='Choose Toon-up with Throw, Squirt, or Sound\nto start with two gags from that attack track.',
                    text_font=font, text_fg=INK, text_scale=0.044, pos=(0, 0, -0.282))
        up = button_art.find('**/QuitBtn_UP')
        down = button_art.find('**/QuitBtn_DN')
        rollover = button_art.find('**/QuitBtn_RLVR')
        self.confirm_button = DirectButton(parent=self, relief=None,
                                           image=(up, down, rollover, up),
                                           image_scale=(1, 1, 1.25),
                                           image3_color=(0.69, 0.64, 0.55, 1),
                                           text='Choose', text_font=font, text_fg=INK,
                                           text_scale=0.064, text_pos=(0, -0.02),
                                           pos=(0, 0, -0.492), command=self.confirm)
        for model in (book, icons, button_art):
            model.removeNode()
        self.update_buttons()

    def toggle(self, track):
        if track in self.selected:
            self.selected.remove(track)
        else:
            if len(self.selected) == 2:
                self.selected.pop(0)
            self.selected.append(track)
        self.update_buttons()

    def update_buttons(self):
        for track, button, mark in zip(self.tracks, self.track_buttons, self.track_marks):
            picked = track in self.selected
            color = Gags.TrackColors[track]
            button['image_color'] = (*color, 1) if picked else (*(0.48 + 0.52 * part for part in color), 1)
            if picked:
                mark.show()
            else:
                mark.hide()
        self.selection_count['text'] = f'Choose two tracks ({len(self.selected)}/2)'
        self.confirm_button['state'] = DGG.NORMAL if len(self.selected) == 2 else DGG.DISABLED

    def confirm(self):
        if len(self.selected) == 2:
            self.confirm_button['state'] = DGG.DISABLED
            self.on_confirm(list(self.selected))
