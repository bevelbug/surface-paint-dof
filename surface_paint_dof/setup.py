"""Own one render layer binding without editing the previous compositor."""
import uuid

import bpy

from . import graph, looks, overscan

OWNER = 'surface_paint_owner'
ANCHOR_SCALE = 'surface_paint_anchor_scale_offset'
PASSES = ('use_pass_z', 'use_pass_position', 'use_pass_cryptomatte_object')
SURFACES = {'MESH', 'CURVE', 'CURVES', 'SURFACE', 'FONT', 'META'}


def opacity(tree, add):
    output = tree.get_output_node('CYCLES')
    if output is None:
        return 1.0
    surface = output.inputs['Surface']
    if not surface.is_linked:
        return 0.0
    shader = surface.links[0].from_node
    if shader.bl_idname == 'ShaderNodeBsdfPrincipled':
        s = shader.inputs['Alpha']
        return s.links[0].from_socket if s.is_linked else s.default_value
    if shader.bl_idname == 'ShaderNodeBsdfTransparent':
        return 0.0
    if shader.bl_idname == 'ShaderNodeMixShader':
        inputs = shader.inputs
        clear = [s.is_linked and s.links[0].from_node.bl_idname == 'ShaderNodeBsdfTransparent'
                 for s in (inputs[1], inputs[2])]
        if all(clear):
            return 0.0
        if any(clear):
            factor = inputs[0].links[0].from_socket if inputs[0].is_linked else inputs[0].default_value
            if clear[0]:
                return factor
            invert = add('ShaderNodeMath', 'Surface Paint Invert Transparency Mix')
            invert.operation = 'SUBTRACT'
            invert.inputs[0].default_value = 1.0
            graph.put(tree, invert.inputs[1], factor)
            return invert.outputs[0]
    return 1.0


def anchors(context, layer, collection, token, mode):
    objects = [obj for obj in collection.all_objects
               if obj.is_editable and obj.type in SURFACES and obj.name in layer.objects]
    if not objects:
        raise RuntimeError('The tracking collection needs an editable surface on the active view layer.')
    materials = set()
    depsgraph = context.evaluated_depsgraph_get()
    for obj in objects:
        obj[token] = 1.0
        materials.update(s.material for s in obj.material_slots if s.material)
        evaluated = obj.evaluated_get(depsgraph)
        materials.update(m.original for m in getattr(evaluated.data, 'materials', ()) if m)
    connected = 0
    for mat in materials:
        tree = mat.node_tree
        if not (mat.is_editable and tree and tree.is_editable):
            continue
        def add(kind, label):
            n = graph.node(tree, kind, label)
            n[OWNER] = token
            n.hide = True
            return n
        attribute = add('ShaderNodeAttribute', 'Surface Paint Object Selection')
        attribute.attribute_type = 'OBJECT'
        attribute.attribute_name = token
        weight = add('ShaderNodeMath', 'Surface Paint Anchor Coverage')
        weight.operation = 'MULTIPLY'
        weight.use_clamp = True
        graph.put(tree, weight.inputs[0], attribute.outputs['Fac'])
        graph.put(tree, weight.inputs[1], opacity(tree, add))
        override = add('ShaderNodeAttribute', 'Surface Paint Anchor Scale')
        override.attribute_type = 'OBJECT'
        override.attribute_name = ANCHOR_SCALE
        weighted_scale = add('ShaderNodeMath', 'Surface Paint Covered Scale')
        weighted_scale.operation = 'MULTIPLY_ADD'
        graph.put(tree, weighted_scale.inputs[0], override.outputs['Fac'])
        graph.put(tree, weighted_scale.inputs[1], weight.outputs[0])
        graph.put(tree, weighted_scale.inputs[2], weight.outputs[0])
        coord = add('ShaderNodeTexCoord', 'Surface Paint Stroke Anchor')
        scale = add('ShaderNodeVectorMath', 'Surface Paint Covered Anchor')
        scale.operation = 'SCALE'
        graph.put(tree, scale.inputs[0], coord.outputs['UV' if mode == 'UV' else 'Object'])
        graph.put(tree, scale.inputs['Scale'], weighted_scale.outputs[0])
        for label, out, into in (('_Anchor', scale.outputs[0], 'Color'), ('_Coverage', weight.outputs[0], 'Value')):
            aov = add('ShaderNodeOutputAOV', 'Surface Paint' + label)
            aov.aov_name = token + label
            graph.put(tree, aov.inputs[into], out)
        # Keep the AOV wiring below the artist's shader.
        y = min((n.location.y for n in tree.nodes if n.get(OWNER) != token), default=0) - 180
        for index, n in enumerate(n for n in tree.nodes if n.get(OWNER) == token):
            n.location = (index * 170, y - 150 * (index % 2))
        connected += 1
    if not connected:
        raise RuntimeError('The tracking collection needs at least one editable node material.')
    return connected


def remove_token(layer, token):
    if not token:
        return
    for obj in bpy.data.objects:
        if obj.is_editable and token in obj:
            del obj[token]
    for mat in bpy.data.materials:
        tree = mat.node_tree
        if not tree or not tree.is_editable:
            continue
        for node in list(tree.nodes):
            if node.get(OWNER) == token:
                tree.nodes.remove(node)
    if layer:
        for suffix in ('_Anchor', '_Coverage'):
            aov = layer.aovs.get(token + suffix)
            if aov:
                layer.aovs.remove(aov)
        layer.update_render_passes()


def drop_unused(root, effect):
    for tree in (root, effect):
        if tree and tree.get(OWNER) and tree.users == 0:
            bpy.data.node_groups.remove(tree)


def build(context):
    scene, layer = context.scene, context.view_layer
    s = scene.surface_paint_dof
    if scene.render.engine != 'CYCLES':
        raise RuntimeError('Choose Cycles before building Surface Paint.')
    if not scene.camera or scene.camera.type != 'CAMERA':
        raise RuntimeError('Choose a scene camera first.')
    if s.root and s.root.get('surface_paint_scene') != scene:
        raise RuntimeError('This scene copy shares a setup. Start with an independent copy of the shot.')
    if s.root and any(other != scene and other.compositing_node_group == s.root for other in bpy.data.scenes):
        raise RuntimeError('Another scene still uses this compositor.')
    if s.root and layer.name != s.layer:
        raise RuntimeError('Switch to the setup’s view layer before rebuilding.')
    if s.overscan_active and scene.compositing_node_group != s.root:
        raise RuntimeError('Disable overscan before replacing its compositor.')
    protected = []
    if s.protected:
        protected = sorted({obj.name for obj in s.protected.all_objects
                            if obj.name in layer.objects and obj.type in SURFACES})
        if not protected or any(',' in name for name in protected):
            raise RuntimeError('Choose a protection collection with rendered surfaces and object names without commas.')

    previous = scene.compositing_node_group
    old_root, old_effect, old_token = s.root, s.effect, s.token
    snapshot = tuple(getattr(layer, flag) for flag in PASSES)
    ownership = tuple(s.owned_flags) if old_root else (False,) * 3
    grease_before = layer.use_pass_grease_pencil
    grease_owned = bool(old_root and s.owns_grease_pass)
    token = 'SPF_' + uuid.uuid4().hex[:8]
    root = bpy.data.node_groups.new('Surface Paint · Cycles Compositor', 'CompositorNodeTree')
    effect = bpy.data.node_groups.new('Surface Paint · Focus and Brushwork', 'CompositorNodeTree')
    root[OWNER] = effect[OWNER] = token
    root['surface_paint_scene'] = scene
    root['surface_paint_revision'] = graph.REVISION
    if s.tracking:
        root['surface_paint_tracking'] = s.tracking
        root['surface_paint_anchor_mode'] = s.anchor_mode
    if s.protected:
        root['surface_paint_protected'] = s.protected
    root['surface_paint_protect_grease'] = s.protect_grease
    try:
        for flag, need in zip(PASSES, (True, True, bool(protected))):
            if need:
                setattr(layer, flag, True)
        if s.protect_grease:
            layer.use_pass_grease_pencil = True
        count = 0
        if s.tracking:
            for name, kind in (('_Anchor', 'COLOR'), ('_Coverage', 'VALUE')):
                aov = layer.aovs.add()
                aov.name, aov.type = token + name, kind
            count = anchors(context, layer, s.tracking, token, s.anchor_mode)
        layer.update_render_passes()
        looks.initialize(s)
        graph.build(scene, effect, bool(count), bool(protected) or s.protect_grease)
        root.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
        render = graph.node(root, 'CompositorNodeRLayers', 'Cycles Render')
        render.scene, render.layer = scene, layer.name
        paint = graph.node(root, 'CompositorNodeGroup', 'Surface Paint DOF')
        paint.node_tree = effect
        for name in ('Image', 'Depth', 'Position'):
            graph.put(root, paint.inputs[name], render.outputs[name])
        if count:
            for name, suffix in (('Anchor', '_Anchor'), ('Anchor Coverage', '_Coverage')):
                graph.put(root, paint.inputs[name], render.outputs[token + suffix])
        coverage = 0.0
        if protected:
            matte = graph.node(root, 'CompositorNodeCryptomatteV2', 'Keep Collection Sharp')
            matte.scene, matte.layer_name = scene, layer.name + '.CryptoObject'
            matte.matte_id = ','.join(protected)
            coverage = matte.outputs['Matte']
        if s.protect_grease:
            grease = graph.node(root, 'CompositorNodeSeparateColor', 'Visible Grease Pencil')
            graph.put(root, grease.inputs[0], render.outputs['Grease Pencil'])
            coverage = graph.math(root, 'Keep Visible Strokes and Surfaces', 'MAXIMUM',
                                  coverage, grease.outputs['Alpha'])
        graph.put(root, paint.inputs['Protected'], coverage)
        output = graph.node(root, 'NodeGroupOutput', 'Output')
        graph.put(root, output.inputs[0], paint.outputs['Image'])
        graph.arrange(root)
        if s.overscan_active:
            overscan.wire(root, paint, s)
    except Exception:
        remove_token(layer, token)
        for flag, value in zip(PASSES, snapshot):
            setattr(layer, flag, value)
        layer.use_pass_grease_pencil = grease_before
        layer.update_render_passes()
        drop_unused(root, effect)
        raise

    if previous != old_root or not old_root:
        s.previous = previous
        s.previous_compositing = scene.render.use_compositing
    scene.compositing_node_group = root
    scene.render.use_compositing = True
    s.root, s.effect, s.layer, s.token = root, effect, layer.name, token
    s.owned_flags = tuple(owned or (getattr(layer, flag) and not before)
                          for flag, before, owned in zip(PASSES, snapshot, ownership))
    s.owns_grease_pass = grease_owned or (s.protect_grease and not grease_before)
    remove_token(layer, old_token)
    drop_unused(old_root, old_effect)
    if s.owned_flags[2] and not protected and not used_pass(scene, layer, 'CryptoObject'):
        layer.use_pass_cryptomatte_object = False
        layer.update_render_passes()
        s.owned_flags[2] = False
    if s.owns_grease_pass and not s.protect_grease and not used_pass(scene, layer, 'Grease Pencil'):
        layer.use_pass_grease_pencil = False
        layer.update_render_passes()
        s.owns_grease_pass = False
    return count


def needs_refresh(s):
    root = s.root
    return (root.get('surface_paint_tracking') != s.tracking
            or (s.tracking and root.get('surface_paint_anchor_mode') != s.anchor_mode)
            or root.get('surface_paint_protected') != s.protected
            or root.get('surface_paint_protect_grease', False) != s.protect_grease)


def used_pass(scene, layer, name):
    for tree in bpy.data.node_groups:
        if tree.bl_idname != 'CompositorNodeTree' or not tree.users:
            continue
        for node in tree.nodes:
            if node.bl_idname == 'CompositorNodeRLayers' and node.scene in (scene, None) and node.layer == layer.name:
                if any(s.is_linked and (s.name == name or s.name.startswith(name))
                       for s in node.outputs):
                    return True
            if name == 'CryptoObject' and node.bl_idname == 'CompositorNodeCryptomatteV2':
                if node.source == 'RENDER' and node.scene in (None, scene):
                    return True
    return False


def remove(scene):
    s = scene.surface_paint_dof
    root, effect = s.root, s.effect
    if root.get('surface_paint_scene') != scene:
        raise RuntimeError('This scene copy shares another scene’s setup.')
    if any(other != scene and other.compositing_node_group == root for other in bpy.data.scenes):
        raise RuntimeError('Another scene still uses this compositor.')
    overscan.disable(scene)
    if scene.compositing_node_group == root:
        scene.compositing_node_group = s.previous
        scene.render.use_compositing = s.previous_compositing
    layer = scene.view_layers.get(s.layer)
    remove_token(layer, s.token)
    s.root, s.effect, s.previous = None, None, None
    s.layer = s.token = ''
    drop_unused(root, effect)
    if layer:
        for flag, owned, name in zip(PASSES, s.owned_flags, ('Depth', 'Position', 'CryptoObject')):
            if owned and not used_pass(scene, layer, name):
                setattr(layer, flag, False)
        if s.owns_grease_pass and not used_pass(scene, layer, 'Grease Pencil'):
            layer.use_pass_grease_pencil = False
        layer.update_render_passes()
    s.owned_flags = (False, False, False)
    s.owns_grease_pass = False
