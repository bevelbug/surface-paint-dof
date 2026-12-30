"""Set up a reversible camera margin and write center-cropped frames."""

from pathlib import Path

import bpy

from . import graph

TAG = 'surface_paint_overscan'


def dimensions(settings):
    width, height, percentage = settings.overscan_resolution
    return max(1, width * percentage // 100), max(1, height * percentage // 100)


def drive(data, path, source, factor=1.0):
    data.driver_remove(path)
    driver = data.driver_add(path).driver
    value = driver.variables.new()
    value.name, value.type = 'source', 'SINGLE_PROP'
    value.targets[0].id_type = 'CAMERA'
    value.targets[0].id = source
    value.targets[0].data_path = path
    driver.type = 'SCRIPTED'
    driver.expression = 'source * ' + repr(factor)


def wire(root, paint, settings):
    width, height = dimensions(settings)
    padded_width, padded_height = settings.overscan_size
    paint.inputs['Delivery Height Ratio'].default_value = height / padded_height
    crop = graph.node(root, 'CompositorNodeCrop', 'Overscan Crop')
    crop[TAG] = True
    crop.location = (paint.location.x + 230, paint.location.y - 200)
    for key, value in (('Image', paint.outputs['Image']), ('X', (padded_width - width) // 2),
                       ('Y', (padded_height - height) // 2), ('Width', width), ('Height', height)):
        graph.put(root, crop.inputs[key], value)
    output = graph.node(root, 'CompositorNodeOutputFile', 'Cropped Render Sequence')
    output[TAG] = True
    output.location = (crop.location.x + 210, crop.location.y)
    output.directory = settings.overscan_folder
    output.file_name = 'paint_####'
    output.format.media_type = 'IMAGE'
    output.format.file_format = 'PNG'
    output.format.color_mode = 'RGBA'
    output.format.color_depth = '16'
    # An unnamed input keeps the filenames as paint_0001.png, etc.
    output.file_output_items.new('RGBA', '')
    graph.put(root, output.inputs[0], crop.outputs['Image'])


def unwire(root):
    if root:
        for node in list(root.nodes):
            if node.get(TAG):
                root.nodes.remove(node)
        paint = root.nodes.get('Surface Paint DOF')
        if paint and paint.inputs.get('Delivery Height Ratio'):
            paint.inputs['Delivery Height Ratio'].default_value = 1.


def enable(scene):
    s, render = scene.surface_paint_dof, scene.render
    root = s.root
    source = scene.camera
    if s.overscan_active:
        raise RuntimeError('Disable the current overscan setup before applying a new margin.')
    if render.engine != 'CYCLES':
        raise RuntimeError('Choose Cycles before enabling Surface Paint overscan.')
    if (not root or root != scene.compositing_node_group
            or root.get('surface_paint_revision') != graph.REVISION
            or root.get('surface_paint_scene') != scene):
        raise RuntimeError('Build or update Surface Paint on this scene before enabling overscan.')
    if not root.is_editable or any(other != scene and other.compositing_node_group == root for other in bpy.data.scenes):
        raise RuntimeError('Use overscan with an editable compositor that belongs to this scene only.')
    if not source or source.data.type not in {'PERSP', 'ORTHO'}:
        raise RuntimeError('Overscan needs a perspective or orthographic scene camera.')
    if render.use_border or render.use_multiview or any(marker.camera for marker in scene.timeline_markers):
        raise RuntimeError('For overscan, turn off Render Region and use a single camera without camera markers or multiview.')
    if not s.overscan_folder.strip() or (s.overscan_folder.startswith('//') and not bpy.data.is_saved):
        raise RuntimeError('Save the blend file or choose an absolute folder for the cropped PNGs.')
    if not Path(bpy.path.abspath(s.overscan_folder)).is_absolute():
        raise RuntimeError('Choose an absolute folder or a path relative to the saved blend file.')

    original = (render.resolution_x, render.resolution_y, render.resolution_percentage)
    s.overscan_resolution = original
    width, height = dimensions(s)
    margin = s.overscan_percent / 200
    padded = (width + 2 * max(1, round(width * margin)), height + 2 * max(1, round(height * margin)))
    if max(padded) > render.bl_rna.properties['resolution_x'].hard_max:
        raise RuntimeError('The padded resolution exceeds Blender’s render size limit. Choose a smaller margin.')
    vertical = source.data.sensor_fit == 'VERTICAL'
    if source.data.sensor_fit == 'AUTO':
        vertical = width * render.pixel_aspect_x < height * render.pixel_aspect_y
        if vertical != (padded[0] * render.pixel_aspect_x < padded[1] * render.pixel_aspect_y):
            raise RuntimeError('Select Horizontal or Vertical Sensor Fit before adding overscan to this aspect ratio.')
    factor = padded[1] / height if vertical else padded[0] / width

    camera_data = source.data.copy()
    camera = None
    try:
        camera = bpy.data.objects.new('Surface Paint Overscan', camera_data)
        camera[TAG] = scene
        camera.hide_select = True
        scene.collection.objects.link(camera)
        follow = camera.constraints.new('COPY_TRANSFORMS')
        follow.target = source
        for path in ('lens', 'dof.focus_distance'):
            drive(camera_data, path, source.data)
        for path in ('sensor_width', 'sensor_height', 'ortho_scale'):
            drive(camera_data, path, source.data, factor)
        for path in ('shift_x', 'shift_y'):
            drive(camera_data, path, source.data, 1. / factor)
        s.overscan_size = padded
        wire(root, root.nodes['Surface Paint DOF'], s)
        s.overscan_source, s.overscan_camera = source, camera
        render.resolution_x, render.resolution_y, render.resolution_percentage = *padded, 100
        if (render.resolution_x, render.resolution_y) != padded:
            raise RuntimeError('The padded resolution is outside Blender’s supported range.')
        scene.camera = camera
        s.overscan_active = True
    except Exception:
        scene.camera = source
        render.resolution_x, render.resolution_y, render.resolution_percentage = original
        s.overscan_source, s.overscan_camera = None, None
        unwire(root)
        if camera:
            bpy.data.objects.remove(camera, do_unlink=True)
        if camera_data.users == 0:
            bpy.data.cameras.remove(camera_data)
        raise


def disable(scene):
    s, render = scene.surface_paint_dof, scene.render
    if not s.overscan_active:
        return
    if not s.root or s.root.get('surface_paint_scene') != scene:
        raise RuntimeError('This overscan setup belongs to another scene.')
    camera, source = s.overscan_camera, s.overscan_source
    if scene.camera == camera:
        scene.camera = source
    if (render.resolution_x, render.resolution_y, render.resolution_percentage) == (*s.overscan_size, 100):
        render.resolution_x, render.resolution_y, render.resolution_percentage = s.overscan_resolution
    unwire(s.root)
    s.overscan_source, s.overscan_camera = None, None
    s.overscan_active = False
    if camera and camera.get(TAG) == scene and not any(other != scene for other in camera.users_scene):
        data = camera.data
        bpy.data.objects.remove(camera, do_unlink=True)
        if data.users == 0:
            bpy.data.cameras.remove(data)
