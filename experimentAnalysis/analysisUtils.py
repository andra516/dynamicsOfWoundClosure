import os
import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.axes_grid1 import make_axes_locatable
from matplotlib import collections, colors, cm, patches, animation, rc, colormaps
from matplotlib import path as mplPath
import pandas as pd
import pickle
import sys
from shapely import geometry
import tifffile
import imageio.v2 as imageio
import skimage as ski

imagingDistanceScale = 123.25 / 512
imagingTimeScale = 2

class AnalysisIO():
    '''
    Class for a collection of file utility functions for accessing, loading, saving different data files.
    '''

    def __init__(self):
        pass

    def getRawDataFilePaths(self, datRootPath, specifiedMovies, fileType, fileExt):
        '''
        Function used for getting a list of file paths for specified movies and specified fileTypes (e.g. 'shape{moiveName}.pkl') datRootPath will in general be '.\jakeDat'
        '''
        moviesInDat = [file for file in os.listdir(datRootPath) if os.path.isdir(os.path.join(datRootPath, file))]
        if specifiedMovies == 'all':
            specifiedMovies = moviesInDat.copy()

        specifiedFilePaths = [os.path.abspath(os.path.join(datRootPath, movie, (fileType + movie + fileExt))) for movie in moviesInDat if movie in specifiedMovies]
        # print(specifiedMovies, specifiedFilePaths)
        return specifiedFilePaths, specifiedMovies

    def getAnalysisFilePaths(self, datRootPath, specifiedMovies, fileType, fileExt, runName=None):
        '''
        Need to rewrite this so it can look for data in different run folders in each movie file.
        '''
        moviesInDat = [file for file in os.listdir(datRootPath) if os.path.isdir(os.path.join(datRootPath, file))]
        # print(moviesInDat)
        if specifiedMovies == 'all':
            specifiedMovies = moviesInDat.copy()

        if runName is not None:
            specifiedFilePaths = [os.path.abspath(os.path.join(datRootPath, movie, runName, (fileType + movie + fileExt))) for movie in moviesInDat if movie in specifiedMovies]
        else:
            specifiedFilePaths = [os.path.abspath(os.path.join(datRootPath, movie, (fileType + movie + fileExt))) for movie in moviesInDat if movie in specifiedMovies]
        # print(specifiedMovies, specifiedFilePaths)
        return specifiedFilePaths, specifiedMovies

    def saveAnimation(self, fname, anim, delete):
        if not os.path.exists(os.path.dirname(fname)):
            os.makedirs(os.path.dirname(fname))
        anim.save(filename=fname, writer='pillow')
        pass

    def stitchFrames(self, framesDir, saveName, delete=True):
        images = []
        frameLabels = [int(os.path.splitext(path)[0]) for path in os.listdir(framesDir)]
        frameLabels.sort()

        for label in frameLabels:
            path = os.path.join(framesDir, f'{str(label)}.png')
        # for path in framePaths:
            images.append(imageio.imread(path))
        
        savePath = os.path.abspath(os.path.join(framesDir, '..', f'{saveName}.gif'))
        imageio.mimsave(savePath, images, loop=0, duration=400)

        
    def saveDataFrame(self, fname, df):
        if not os.path.exists(os.path.dirname(fname)):
            os.makedirs(os.path.dirname(fname))

        df.to_pickle(fname)
        pass

    def saveObj(self, fname, obj, delete=False):
        '''
        Saving a single instance of a class to a specified path. fname must include full path and .pkl extension
        '''
        if not os.path.exists(os.path.dirname(fname)):
            os.makedirs(os.path.dirname(fname))
        
        with open(fname, 'wb') as outp:
            pickle.dump(obj, outp, -1)

        if delete:
            del obj
        pass

    def loadObj(self, fname):
        with open(fname, 'rb') as inp:
            obj = pickle.load(inp)
        return obj

    def loadNumpyZArrays(self, fname):
        npzfile = np.load(fname)
        return npzfile

    def make_directories(self, fname):
        if not os.path.exists(os.path.dirname(fname)):
            os.makedirs(os.path.dirname(fname))
        pass

    def saveTIFFile(self, fname, array, metadata=None):
        self.make_directories(fname)
        if metadata is not None:
            tifffile.imwrite(fname, array, imagej=True, metadata=metadata)
        else:
            tifffile.imwrite(fname, array)
        pass

    def loadTIFFile(self, fname):
        return ski.io.imread(fname).astype(np.uint8)

    def get_start_time(self, movieName):
        '''
        For reading in delay between wounding and start of imaging.
        '''
        woundDetailsDf = pd.read_excel(f'./jakeDat/woundDetails.xlsx')
        # print(woundDetailsDf.head())
        woundDetailsDf = woundDetailsDf[woundDetailsDf['Filename']==movieName]
        return woundDetailsDf['Start Time'].values[0]

class Cleaner():
    ''' TO DO:
    Need this to take a list of specified movies and what kind of dat needs cleaning (isnt it just shape dat?) 
    Then will iterate through these movies and can remove boundary cells, large cells, etc.
    '''
    def __init__(self):
        ## 
        pass

    def remove_boundary_cells(self, df):
        '''
        Removes polygons corresponding to cells likely to be partially outside the imaging field of view.
        Criteria for exclusion: 1) more than one vertex of the polygon is on the field of view boundary (within small tolerance) AND 2) the centroid of the polygon is very close to the field
        of view boundary.
        '''
        cellInsideViewBools = np.ones(len(df))
        
        polys = df['Polygon'][:]
        centroids = np.array(df['Centroid'][:].to_list())

        xMin, xMax = 2, 510
        yMin, yMax = 2, 510
        viewCentre = np.array([[0.5*(xMin+xMax), 0.5*(yMin+yMax)]])

        for k, poly, centroid in zip(range(len(df)), polys, centroids):
            vertices = np.array(poly.exterior.coords)
            verticesOutsideBools = all_distances(vertices, viewCentre, normOrd=np.inf) >= (xMax-xMin)/2
            centroidOutsideBool = (all_distances(centroid.reshape(1,2), viewCentre, normOrd=np.inf) >= (xMax-xMin)/2 - 5)[0,0]
            if np.sum(verticesOutsideBools)>=1 and centroidOutsideBool:
                cellInsideViewBools[k] = 0
        
        return df[cellInsideViewBools.astype(bool)]
    
    def remove_missegmented_polygons(self, df, quantityCode, quantityCutoff):
        '''
        Removes any cells from the shape df that have a given quantity above specified cut-off.
        '''
        return df[df[quantityCode]<quantityCutoff]
    
    def remove_large_aspect_polygons(self, df):
        '''
        updated version of above function that removes cells with perimeter**2/area > 25
        '''
        bools = (np.array(df['Perimeter'])**2 / np.array(df['Area'])) < 25
        return df[bools]


class PlottingHelper():

    def __init__(self):
        ## Set up plotting preferences:
        plt.style.use('fast')
        plt.rcParams['lines.linewidth'] = 2
        plt.rcParams['axes.grid'] = True
        plt.rcParams['axes.labelsize'] = 14
        plt.rcParams['xtick.labelsize'] = 14
        plt.rcParams['ytick.labelsize'] = 14
        plt.rcParams['figure.figsize'] = (6,6)
        plt.rcParams['figure.titlesize'] = 18
        plt.rcParams['axes.titlesize'] = 18
        plt.rcParams['grid.alpha'] = 0.5

        rc('font', **{'family': 'serif', 'serif': ['Helvetica']})
        rc('text', usetex=True)

        # generate the color scheme
        self.cs = plt.rcParams['axes.prop_cycle'].by_key()['color']

        self.ioHelper = AnalysisIO()
        self.define_jetTwice()

    def set_ax_background_colour(self, figAxInds, backgroundColor=None):

        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        ax.set_facecolor(backgroundColor)

    def add_colorbar(self, figAxInds, cMapCode, vLims, clip=True, position='right', orientation='vertical'):
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        norm, mapper = self.get_colormap(vLims, cmapCode=cMapCode)
        # divider = make_axes_locatable(ax)
        ax.figure.colorbar(mapper, ax=fig.axes, orientation=orientation, pad=0.02, shrink=0.8)
    
        pass

    def plot_cell_outlines(self, figAxInds, dft, color=None, alpha=None, linewidth=None):
        '''
        Plots the cell outlines onto a specified figure
        '''
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        nCells = len(dft)
        ax.grid(False)

        if color==None:
            color = 'black'
        if alpha == None:
            alpha = 0.3

        cellPatches = []
        for cellInd in range(nCells):
            polygonCoords = np.array(dft.iloc[cellInd]['Polygon'].exterior.coords)
            polygon = patches.Polygon(polygonCoords,
                                      closed=True)
            cellPatches.append(polygon)
            
        cellPatchCollection = collections.PatchCollection(cellPatches, alpha=alpha)
        cellPatchCollection.set_edgecolor(color)
        cellPatchCollection.set_facecolor('none')
        cellPatchCollection.set_linewidth(linewidth)

        ax.add_collection(cellPatchCollection)

        pass

    def get_colormap(self, vLims, cmapCode, clip=True):
        norm = colors.Normalize(vmin=vLims[0], 
                                vmax=vLims[1],
                                clip=True)
        mapper = cm.ScalarMappable(norm=norm, 
                                   cmap=cmapCode)
        
        return norm, mapper
    
    def define_jetTwice(self):
        ''' Colormap used for displaying angle of nematics -- its periodic, (twice) '''
        jet = colormaps['jet'].resampled(256)
        jet_r = colormaps['jet_r'].resampled(256) ## reversed version of jet
        ## stack colors together
        jetTwiceColors = np.concatenate((jet_r(np.linspace(0,1,256)), jet(np.linspace(0,1,256))))
        jetTwice = colors.ListedColormap(jetTwiceColors)
        ## now register as a matplotlib colormap
        colormaps.register(cmap=jetTwice, name='jetTwice',force=True)
        pass
    
    def plot_cells_with_heat_attribute(self, figAxInds, dft, attributes, vLims, alpha=0.3, outlineColor='black', fillColorCode='Reds', colorbar=False):
        
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        nCells = len(dft)
        # print(nCells)
        ax.grid(False)

        cellPatches = []
        
        norm,mapper = self.get_colormap(vLims=vLims, 
                                        cmapCode=fillColorCode,
                                        clip=True)

        for cellInd in range(nCells):
            polygonCoords = np.array(dft.iloc[cellInd]['Polygon'].exterior.coords)
            polygon = patches.Polygon(polygonCoords,
                                      closed=True)
            cellPatches.append(polygon)
            
        cellPatchCollection = collections.PatchCollection(cellPatches, alpha=alpha)
        cellPatchCollection.set_facecolor(mapper.to_rgba(attributes))
        cellPatchCollection.set_edgecolor(outlineColor)
        ax.add_collection(cellPatchCollection)

        # fig.colorbar(mapper, ax=ax)
    
        return cellPatches
    
    def plot_cell_directors(self, figAxInds, dft, directorAlpha, color='black'):
        
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        nCells = len(dft)
        # print(nCells)
        # ax.grid(False)
        cellCentroids = np.stack(dft['Centroid'],axis=0)
        cellOrientations = np.stack(dft['Orientation'],axis=0)/np.pi*180 ## patches.Rectangle measures angles in degs not rads
        directorArrowAspect = 0.1
        width = 10
        height = directorArrowAspect*width

        directorPatches=[]
        for pos, angle in zip(cellCentroids, cellOrientations):
            directorPatch = patches.Rectangle(pos-np.array([width/2,0]),
                                              width,
                                              height,
                                              angle=angle,
                                              rotation_point='center')
            directorPatches.append(directorPatch)

        patchCollection = collections.PatchCollection(directorPatches, alpha=directorAlpha)
        patchCollection.set_facecolor(color)
        ax.add_collection(patchCollection)
        pass
    
    def display_projected_surface_image(self, figAxInds, movieName, t, alpha=1):

        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        ## Read in the focused surface image at the correct time:
        stack = ski.io.imread(f'./jakeDat/{movieName}/focus{movieName}.tif')[t,::-1,:,:]  ## the y-coords need to be flipped

        ax.imshow(stack, origin='lower', alpha=alpha)
        pass

    def plot_segmentation_mask(self, figAxInds, mask, alpha=0.5, cmap='Reds'):
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        ax.imshow(mask, origin='lower', alpha=alpha, cmap=cmap)
        pass

    def plot_heatmap(self, figAxInds, vals, xs, ys, mask, cMapCode, vLims, colourbar):
        '''
        vals should be a (len(xs), len(ys)) array, giving the values of a given field at each point on the image
        '''
        if mask is None:
            mask = np.ones((len(xs), len(ys)))
        if vLims is None:
            vLims = (np.min(vals), np.max(vals))
            
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        ## Create the colour mapper
        norm = colors.Normalize(vmin=vLims[0], vmax=vLims[1], clip=True)
        mapper = cm.ScalarMappable(norm=norm, cmap=cMapCode)
        ## Heatmap onto figure
        xRes = np.diff(xs)[0]
        yRes = np.diff(ys)[0]

        heatMapBoxes = []
        for kx, x in enumerate(xs):
            for ky, y in enumerate(ys):
                if mask is not None:
                    if mask[kx,ky] == 1:
                        boxCoords = np.array(geometry.box(x-xRes/2, y-yRes/2, x+xRes/2, y+yRes/2).exterior.coords)
                        heatMapBox, = ax.fill(boxCoords[:,0], boxCoords[:,1], color=mapper.to_rgba(vals[kx,ky]))
                        heatMapBoxes.append(heatMapBox)
                else:
                    boxCoords = np.array(geometry.box(x-xRes/2, y-yRes/2, x+xRes/2, y+yRes/2).exterior.coords)
                    heatMapBox, = ax.fill(boxCoords[:,0], boxCoords[:,1], color=mapper.to_rgba(vals[kx,ky]))
                    heatMapBoxes.append(heatMapBox)
        
        if colourbar:
            fig.colorbar(mappable=mapper, ax=ax)

        return heatMapBoxes
    
    def plot_pcolormesh(self, figAxInds, vals, xs, ys, mask, cMapCode, vLims, alpha=0.5, colourBar=True):

        figInd, axInd = figAxInds
        if mask is None:
            mask = np.ones((len(xs), len(ys)))
        if vLims is None:
            vLims = (np.min(vals), np.max(vals))

        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        xx, yy = np.meshgrid(xs, ys)
        print(vLims)
        c = ax.pcolormesh(xx,
                          yy,
                          vals.T,
                          vmax=vLims[0],
                          vmin=vLims[1],
                          alpha=alpha,
                          cmap=cMapCode)
        if colourBar:
            
            divider = make_axes_locatable(ax)
            cax = divider.append_axes('right', size='5%', pad=0.05)
            fig.colorbar(c, cax=cax)
        return c

    def plot_director_field(self, figAxInds, phis, xs, ys, mask, color='black'):
        '''
        Plots director field onto specified figure
        '''
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        # ax.plot([0,512],[0,512], color='black', linewidth=20)
        if mask is None:
            mask = np.ones((len(xs), len(ys)))

        quiverDat = []
        arrowLength = np.diff(xs)[0] ## Arrow length given by coarsegraining resolution
        arrowWidth = 0.1*arrowLength
        phis = phis

        for ky in range(len(ys)):
            for kx in range(len(xs)):
                if mask[kx,ky] == 1:
                    quiverDat.append([xs[kx], ys[ky], arrowLength*np.cos(phis[kx,ky]), arrowLength*np.sin(phis[kx,ky])])

        quiverDat = np.array(quiverDat)
        quiverCollection = ax.quiver(quiverDat[:,0],
                                     quiverDat[:,1],
                                     quiverDat[:,2],
                                     quiverDat[:,3],
                                     angles='xy',
                                     scale_units='xy',
                                     scale=1,
                                     color=color,
                                     units='xy',
                                     width=arrowWidth,
                                     headlength=0,
                                     headaxislength=0,
                                     pivot='mid')

        return quiverCollection

    def plot_defects(self, figAxInds, rDefects, charges, phi0s):
        
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        nDefects = len(charges)
        # print(nDefects)

        defectCollection = []

        for defectInd in range(nDefects):
            if (charges[defectInd] - (-1/2)) < 0.0001:
                color='blue'
                phiLegs = (-phi0s[defectInd] + np.pi * np.arange(0,3,1))/(charges[defectInd]-1)
                        
            elif (charges[defectInd] - (+1/2)) < 0.0001:
                color='red'
                phiLegs = [-phi0s[defectInd]/(charges[defectInd]-1)]
            else:
                color='black'
                phiLegs = []
                # raise NotImplementedError('Only +1/2, -1/2 charges implemented so far')
            
            xDefect, yDefect  = rDefects[defectInd,:]
            # print(xDefect, yDefect)

            defectCentre = ax.scatter(xDefect, yDefect, marker='o', color=color, s=50)
            defectCollection.append(defectCentre)
            L = 12
            for phiLeg in phiLegs:
                leg, = ax.plot([xDefect, xDefect+L*np.cos(phiLeg)], [yDefect, yDefect+L*np.sin(phiLeg)], color=color)
                defectCollection.append(leg)

        return defectCollection
    
    def plot_time_annotation(self, figAxInds, t, pos):
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        text = ax.text(pos[0], pos[1], s=f'$t = {t}$', horizontalalignment='right', verticalalignment='top', 
                       bbox=dict(facecolor='white', alpha=1))
        return text
    
    def plot_wound_polygon(self, figAxInds, movieName, t, fillColor=None, alpha=1, linewidth=2, majorMinorAxes=False, majorMinorAxesColor='black', majorMinorAlpha=1):
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        woundSiteDf = self.ioHelper.loadObj(f'./jakeDat/{movieName}/woundSite{movieName}.pkl')
        woundPolygon = woundSiteDf.iloc[t]['Polygon']

        polygonCoords = np.array(woundPolygon.exterior.coords)
        woundPatch = patches.Polygon(polygonCoords,closed=True,fill=False,edgecolor='white', linewidth=linewidth, linestyle='--')

        # woundPatch = patches.Patch(polygon, edgecolor='black', fill=False, linewidth=2)
        # woundPatch.set_edgecolor()
        # woundPatchCollection.set_facecolor(fillColor)
        # woundPatch.set_linewidth(2)

        ax.add_patch(woundPatch)

        if majorMinorAxes:
            ## Taken from jakeCode/processData/cellProperties.py
            def centroid(polygon):
                """takes polygon and finds the certre of mass in (x,y)"""

                polygon = geometry.polygon.orient(polygon, sign=1.0)
                pts = list(polygon.exterior.coords)
                x = [c[0] for c in pts]
                y = [c[1] for c in pts]
                sx = 0
                sy = 0
                a = polygon.area
                for i in range(len(pts) - 1):
                    sx += (x[i] + x[i + 1]) * (x[i] * y[i + 1] - x[i + 1] * y[i])
                    sy += (y[i] + y[i + 1]) * (x[i] * y[i + 1] - x[i + 1] * y[i])
                cx = sx / (6 * a)
                cy = sy / (6 * a)
                return (cx, cy)

            def inertia(polygon):
                """takes the polygon and finds its inertia tensor matrix"""

                polygon = geometry.polygon.orient(polygon, sign=1.0)
                pts = list(polygon.exterior.coords)
                x = [c[0] for c in pts]
                y = [c[1] for c in pts]
                sxx = 0
                sxy = 0
                syy = 0
                a = polygon.area
                cx, cy = centroid(polygon)
                for i in range(len(pts) - 1):
                    sxx += (y[i] ** 2 + y[i] * y[i + 1] + y[i + 1] ** 2) * (
                        x[i] * y[i + 1] - x[i + 1] * y[i]
                    )
                    syy += (x[i] ** 2 + x[i] * x[i + 1] + x[i + 1] ** 2) * (
                        x[i] * y[i + 1] - x[i + 1] * y[i]
                    )
                    sxy += (
                        x[i] * y[i + 1]
                        + 2 * x[i] * y[i]
                        + 2 * x[i + 1] * y[i + 1]
                        + x[i + 1] * y[i]
                    ) * (x[i] * y[i + 1] - x[i + 1] * y[i])
                Ixx = sxx / 12 - a * cy ** 2
                Iyy = syy / 12 - a * cx ** 2
                Ixy = sxy / 24 - a * cx * cy
                I = np.zeros(shape=(2, 2))
                I[0, 0] = Ixx
                I[1, 0] = -Ixy
                I[0, 1] = -Ixy
                I[1, 1] = Iyy
                I = I / a ** 2
                return I

            def qTensor(polygon):

                S = -inertia(polygon)
                TrS = S[0, 0] + S[1, 1]
                I = np.zeros(shape=(2, 2))
                I[0, 0] = 1
                I[1, 1] = 1
                q = S - TrS * I / 2
                return q

            def shapeFactor(polygon):
                """Using the inertia tensor matrix it products the shape factor of the polygon"""

                I = inertia(polygon)
                D = np.linalg.eig(I)[0]
                e1 = D[0]
                e2 = D[1]
                SF = abs((e1 - e2) / (e1 + e2))
                return SF

            woundInertia = inertia(woundPolygon)
            woundCentroid = centroid(woundPolygon)
            vals, vecs = np.linalg.eig(woundInertia)
            print(vals, vecs)
            vals = vals[::-1]
            eigenvecPatches = []

            directorArrowAspect = 0.02
            # width = 10
            # height = lambda width: directorArrowAspect * width

            maxWidth = 120
            widthMultiplier = maxWidth/np.max(vals)
            # width = lambda eval: widthMultiplier * eval
            # height = lambda width: directorArrowAspect * widthMultiplier * eval

            for k in range(1):          
                eigenvecPatch = patches.Rectangle(woundCentroid - np.array([widthMultiplier*vals[k]/2,0]),
                                                  widthMultiplier * vals[k],
                                                  maxWidth * directorArrowAspect,
                                                  angle=np.arctan2(vecs[1,k], vecs[0,k])*180/np.pi,
                                                  rotation_point='center')
                eigenvecPatches.append(eigenvecPatch)

            majorMinorCollection = collections.PatchCollection(eigenvecPatches, alpha=majorMinorAlpha)
            majorMinorCollection.set_facecolor(majorMinorAxesColor)
            ax.add_collection(majorMinorCollection)

        pass

    def plot_polygon(self, figAxInds, polygon, fillColor=None, alpha=1):
        '''
        For adding specified shapely polygons to plots. Useful for visualising radial bands
        Uses some functions useful for defining matplotlib patches with holes in them,
        taken from https://sgillies.net/2010/04/06/painting-punctured-polygons-with-matplotlib.html
        '''
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        def ring_coding(ob):
            # The codes will be all "LINETO" commands, except for "MOVETO"s at the
            # beginning of each subpath
            n = len(ob.coords)
            codes = np.ones(n, dtype=mplPath.Path.code_type) * mplPath.Path.LINETO
            codes[0] = mplPath.Path.MOVETO
            return codes

        def pathify(polygon):
            # Convert coordinates to path vertices. Objects produced by Shapely's
            # analytic methods have the proper coordinate order, no need to sort.
            vertices = np.concatenate(
                            [polygon.exterior.coords]
                            + [r.coords for r in polygon.interiors])
            codes = np.concatenate(
                        [ring_coding(polygon.exterior)]
                        + [ring_coding(r) for r in polygon.interiors])
            return mplPath.Path(vertices, codes)

        polygonPath = pathify(polygon)
        patch = patches.PathPatch(polygonPath,
                                  facecolor='none',
                                  linewidth=1.5,
                                  edgecolor='white',
                                  linestyle='-',
                                  alpha=1)
        
        ax.add_patch(patch)       
        pass

    def add_scale_bar(self, figAxInds, widthInMuM, position=(0, 0), color='white'):
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]

        scaleBarRectangle = patches.Rectangle(xy=position,
                                              width=widthInMuM/imagingDistanceScale,
                                              height=10,
                                              facecolor='white',
                                              edgecolor='white')
        ax.add_patch(scaleBarRectangle)

        pass

    def convert_plot_to_numpy_image(self, figAxInds):
        figInd, axInd = figAxInds
        fig = plt.figure(figInd)
        ax = fig.axes[axInd]
        canvas = fig.canvas
        # taken from stackoverflow.com/questions/35355930/figure-to-imag-asa-numpy-array
        canvas.draw()
        image_flat = np.frombuffer(canvas.tostring_rgb(),dtype='uint8') # (H * W* 3, )
        image = image_flat.reshape(*reversed(canvas.get_width_height()),3)

        return image
    
    def convert_to_grayscale(self, im):
        '''
        im should have dimensions (X,Y,3)
        '''
        grayIm = np.einsum('ijc,c',im,np.array([0.2989,0.5870, 0.1140]))
        return grayIm
    
    def create_segmentation_mask(self, dft):
        ## The idea here is to plot all the segmented cells, save this plot as an image of the correct size
        ## then snap values to 0 or 255 to signify if there are cells or not
        fig = plt.figure(0, (5,5), dpi=512/5) ## dimensions and dpi chosen such that when you convert to image, you'll get 512 x 512 image
        ax = fig.add_subplot(111)
    
        self.plot_cells_with_heat_attribute(figAxInds=(0,0),
                                            dft = dft,
                                            attributes=np.zeros(len(dft)), ## cells will appear as white
                                            alpha=1,
                                            vLims=[0,1],
                                            outlineColor='white', ## with white outlines
                                            fillColorCode='Blues',
                                            colorbar=False)
        
        ax.set_facecolor('black') ## set the background (i.e. where there aren't cells) to black
        ax.set_xlim([0,512])
        ax.set_ylim([0,512])
        ax.set_xticks([])
        ax.set_yticks([])
        fig.tight_layout(pad=0)

        mask = self.convert_plot_to_numpy_image(figAxInds=(0,0))
        fig.clear() ## need to clear the figure between frames... 
        mask = self.convert_to_grayscale(mask)
        mask = np.where(mask > 255/2, 255, 0)
        return mask

class CoarseGraining():

    def __init__(self):
        pass

    def coarse_grain_field(self,gridXs,gridYs,xs,ys,fs,Lambda,mask):
        '''
        :param gridXs: x positions where you want to know smoothed field
        :param gridYs: y positions where you want to know smoothed field
        :param xs: x positions where you know the value of field f (off grid)
        :param ys: y positions where you know the value of field f (off grid)
        :param fs: value sof field f at each of these positions
        :param Lambda: coarse graining length/window length
        '''
        ## (len(gridX)*len(gridY), 2) array
        # first index is the 'pixel number' where we count down the rows, then across the columns
        gridPositions = np.array([[x,y] for y in gridYs for x in gridXs])
        offGridPositions = np.stack([xs, ys],axis=1)
        # print(offGridPositions.shape)

        ### Evaluate distances between grid (where you want to know averaged field) and off grid (where you know the field) positions
        distances = all_distances(gridPositions, offGridPositions, normOrd=2) ## (nGridPoints, nOffGridPoints) matrix - calculates L2 distances between all combinations of points
        # print(distances.shape)
        gaussianWeights = self.gaussian(distances, Lambda) ## (nGridPoints, nOffGridPoints) - applies a gaussian to the distances squared
        # print(gaussianWeights.shape)
        densityList = np.sum(gaussianWeights, axis=1) ## shape (nGridPoints,) - sums over all cells to get ~ # cells counted in ball rad Lambda around each gridPosition
        # print(densityList.shape)
        ## The above isn't normalised yet -- doesn't correctly account for missing data. Normalisation isn't needed for coarse-graining fields though so will correct after
        averagedFieldList = np.einsum('c,nc', fs, gaussianWeights)/(densityList) ## shape (nGridPoints,) weighted sum of field values over all off grid positions

        ## Now do the density normalisation by correctly calculating area around each gridPosition, taking into account the correct segmentation mask.
        densityNormalisationList = self.density_normalisation(mask, gridPositions, Lambda=Lambda)
        densityList = densityList/densityNormalisationList
        
        ## Now reshape all arrays into usual matrix form:
        density = densityList.reshape((len(gridXs),len(gridYs)), order='F') ## order='F' ensures you count the averaging points DOWN the columns.
        averagedField = averagedFieldList.reshape((len(gridXs),len(gridYs)), order='F')

        return (density, averagedField, densityNormalisationList.reshape((len(gridXs),len(gridYs)), order='F'))
    
    def crop_matrix(self,mat,i,j,l,pad=True):
        '''
        Provided `l` is odd, this should give you a square matrix...
        '''
        if pad:
            ### Pad each side of the matrix with at least enough to accomodate (x,y) on boundaries
            halfPadWidth = int((l-1)/2) 
            paddedMat = np.pad(mat.astype(float), ((halfPadWidth,halfPadWidth),(halfPadWidth,halfPadWidth)), 'constant', constant_values=(np.nan,))
            ### shift 'excess' by half pad width
            iMin = int(halfPadWidth+i-(l-1)/2)
            iMax = int(halfPadWidth+i+(l-1)/2)
            jMin = int(halfPadWidth+j-(l-1)/2)
            jMax = int(halfPadWidth+j+(l-1)/2)

            croppedMat = paddedMat[iMin:iMax+1, jMin:jMax+1]
            return croppedMat
        else:
            raise NotImplementedError
    # def crop_matrix(self,mat,x,y,l,pad=True):
    #     '''
    #     Crop an array -- will tend to use for 2d masks -- around a pixel coordinate (x,y) (Python numbering) in window of total side length `l`
    #     '''
    #     ## Edge of crop is either right of left edge or at left edge
    #     xmin = np.max([0, int(x-(l-1)/2)])
    #     xmax = np.min([mat.shape[0]-1, int(x+(l-1)/2)])
    #     ymin = np.max([0, int(y-(l-1)/2)])
    #     ymax = np.min([mat.shape[1]-1, int(y+(l-1)/2)])

    #     croppedMat = mat[xmin:xmax+1, ymin:ymax+1]

    #     if pad:
    #         ### Calculates overshoot for padding array
    #         padLeft = 0 if int(x-(l-1)/2)>0 else np.abs(int(x-(l-1)/2))
    #         padRight = 0 if int(x+(l-1)/2)<=mat.shape[0]-1 else np.abs(int(x+(l-1)/2)-(mat.shape[0]-1))
    #         padTop = 0 if int(y-(l-1)/2)>0 else np.abs(int(y-(l-1)/2))
    #         padBottom = 0 if int(y+(l-1)/2)<=mat.shape[1]-1 else np.abs(int(y+(l-1)/2)-(mat.shape[1]-1))
    #         ## Pads matrix (if it goes outside frame) with nans
    #         paddedMask = np.pad(croppedMat.astype(float), ((padLeft,padRight),(padTop,padBottom)), 'constant', constant_values=(np.nan,))
    #         return paddedMask
    #     else:
    #         return croppedMask
    
    def density_normalisation(self,mask,gridPositions,Lambda):
        normalisationList = np.zeros((gridPositions.shape[0],)) # shape (nGridPoints,)
        for gridInd, (x,y) in enumerate(gridPositions):
            ## Crop the mask matrix around the coarse-graining position (x,y) with window width l given by 4 times Lambda
            ## This ensures the exponential is really really close to zero.
            ## Also want window width l to be an odd number so add 1
            cropWidth = 4*Lambda + 1
            ## Cartesian coordinate (x,y) needs to be converted to matrix (i,j) coordinates for cropping the mask, i.e. (x,y) -> (i, j) = (mask.shape[0]-y, x) because of the way images are indexed
            i, j = int(mask.shape[0] - y), int(x)
            croppedMask = self.crop_matrix(mask,i,j,l=cropWidth,pad=True) ## Returns a cropped version of the 'correct segmentation' mask centered on (x,y). Will have nanvalues in elements outside imaging frame
            gaussianKernel = self.gaussian_kernel(l=cropWidth, sig=Lambda) ## Create a gaussian kernel of same dimensions as cropped mask
            
            weightedMask = croppedMask * gaussianKernel
            normalisationList[gridInd] = np.nansum(weightedMask)
        
        return normalisationList
    
    def get_heatmap_edges(self, gridXs, gridYs):
        '''
        Used for converting between points (gridXs, gridYs) that fields are coarse-grained at
        to the edges of squares used for plotting heatmaps.
        '''
        xDiff = np.diff(gridXs)[0]
        yDiff = np.diff(gridYs)[0]

        xGridEdges = np.zeros(len(gridXs)+1)
        yGridEdges = np.zeros(len(gridYs)+1)

        xGridEdges[:-1] = gridXs - xDiff/2
        yGridEdges[:-1] = gridYs - yDiff/2

        xGridEdges[-1] = gridXs[-1] + xDiff/2
        yGridEdges[-1] = gridYs[-1] + yDiff/2

        return (xGridEdges, yGridEdges)

    def gaussian(self, x, s):
        return np.exp(-x**2/(s**2))

    def gaussian_kernel(self, l=5, sig=1.):
        '''
        Taken from https://stackoverflow.com/questions/29731726/how-to-calculate-a-gaussian-kernel-matrix-efficiently-in-numpy
        '''
        ax = np.linspace(-(l - 1) / 2., (l - 1) / 2., l)
        gauss = np.exp(- np.square(ax) / np.square(sig))
        kernel = np.outer(gauss, gauss)
        return kernel


def clean_shape_dat(specifiedMovies):
    ''' function for executing the different methods of the Cleaner class and saving cleaned shape data '''
    ioHelper = AnalysisIO()
    cleanHelper = Cleaner()
    specifiedFilePaths, specifiedMovies = ioHelper.getRawDataFilePaths(datRootPath="./jakeDat", 
                                                                       specifiedMovies=specifiedMovies, 
                                                                       fileType='shape', fileExt='.pkl')

    for fPath, movieName in zip(specifiedFilePaths,specifiedMovies):
        print(f'Cleaning {movieName}')
        df = ioHelper.loadObj(fPath)

        df = cleanHelper.remove_boundary_cells(df)
        df = cleanHelper.remove_missegmented_polygons(df, quantityCode='Area', quantityCutoff=1800)
        df = cleanHelper.remove_missegmented_polygons(df, quantityCode='Perimeter', quantityCutoff=150)

        newPath = os.path.abspath(f"./jakeDat/{movieName}/cleanedShape{movieName}.pkl")
        # print(newPath)
        ioHelper.saveObj(newPath, df, delete=True)

    pass

def calculate_correct_segmentation_mask(specifiedMovies):
    '''
    Function for calculating the mask of 1s and 0s indicating correct segmentation of the tissue, using the cleanedShape{movieName}.pkl files
    '''
    ioHelper = AnalysisIO()
    cleaner = Cleaner()
    plottingHelper = PlottingHelper()
    specifiedFilePaths, specifiedMovies = ioHelper.getRawDataFilePaths(datRootPath="./jakeDat", 
                                                                        specifiedMovies=specifiedMovies, 
                                                                        fileType='cleanedShape', fileExt='.pkl')
    print(specifiedFilePaths)
    for fPath, movieName in zip(specifiedFilePaths, specifiedMovies):
        print(fPath)
        print(f'Calculating correct segmentation mask for {movieName}')
        df = ioHelper.loadObj(fPath)
        numTs = len(df['Time'].unique())
        tissueMask = np.zeros((numTs, 512, 512), dtype=np.uint8)
        for t in range(numTs):
            if t % 10 == 0:
                print(f'At time {t}')
            ## The idea here is to plot all the segmented cells, save this plot as an image of the correct size
            ## then snap values to 0 or 255 to signify if there are cells or not!
            mask = plottingHelper.create_segmentation_mask(df[df['Time']==t])

            if mask.shape == (512, 512):
                tissueMask[t,:,:] = mask
            else:
                print('Wrong shape mask!')

        fname = f"./jakeDat/{movieName}/correctSegmentMask{movieName}.tif"
        ioHelper.saveTIFFile(fname, tissueMask, metadata={'axes':'TYX'})

        continue
    
def all_distances(r1, r2, normOrd=1):
    '''
    r1 and r2 should be arrays of dimension (n1 x d), (n2 x d) where d is the dimensionality (usually 2) and ni is the number of points
    Returns an (n1 x n2) matrix giving all the combinations of distances between points encoded in r1 and r2
    '''
    ## Change shapes of r1 and r2;
    r1Reshaped = r1[:,:,np.newaxis] # shape: (n1 x d x 1)
    # print(r1Reshaped.shape)
    r2Reshaped = r2[:,:,np.newaxis].T # shape (n2, d, 1).T = (1, d, n2)
    # print(r2Reshaped.shape)
    displacements = r1Reshaped-r2Reshaped
    # (displacements).shape

    distances = np.linalg.norm(displacements, ord=normOrd, axis=1)
    # print(distances.shape)
    return distances

def rotate_matrix(mat, theta):
    rotMat = np.array([[np.cos(theta), -np.sin(theta)],[np.sin(theta), np.cos(theta)]])
    rotatedMatrix = rotMat.T @ mat @ rotMat
    return rotatedMatrix

def wrapNematicAngles(x, a=-np.pi/2, b=np.pi/2):
    '''
    Wrap values of x (intended to be angles) to be measured between a and b
    Useful for measuring angles with respect to y axis (instead of x axis which
    arctan2 does) (i.e. shifting angles by pi/2 but preserving info about director)
    '''
    return x - (b-a)*(x>=b)

def decompose_q(q):
    qMag = np.sqrt(q[0,0]**2 + q[1,0]**2)
    qUnit = q/qMag
    return qMag, qUnit

def create_helpers():
    ioHelper = AnalysisIO()
    cleanerHelper = Cleaner()
    plottingHelper = PlottingHelper()
    return (ioHelper, cleanerHelper, plottingHelper)


if __name__ == '__main__':
    ioHelper = AnalysisIO()
    # ioHelper.get_start_time('Unwound18h13')

    print(os.getcwd())
    # clean_shape_dat('all')
    calculate_correct_segmentation_mask(['TestDat'])
    
    # dirname = os.path.abspath(
    #             os.path.join(os.getcwd(),
    #                         'henryAnalysis',
    #                         'WoundL18h10',
    #                         'defectAnalysisRun5',
    #                         'frames'))
  
    # ioHelper.stitchFrames(framesDir=dirname,
    #                       saveName='chargeDensity')

    # specifiedMovies = 'all'
    # fileType = 'shape'
    # fileExt = '.pkl'

    # print(getFilePaths(specifiedMovies, fileType, fileExt))

    # rootPath = '.\henryAnalysis'

    # a = np.array([0,1,2])
    # b = np.array([4,5,65])
    # c = np.eye(10)

    # path = os.path.join(rootPath, 'test', 'testing')
    # # fig = plt.figure(1)
    # # ax = fig.add_subplot(111)
    # # ax.plot(np.random.rand(10), np.random.rand(10))
    # # saveFigures(paths, [fig])
    # print(path+'.npz')
    # loadedFile = np.load(path+'.npz')
    # print(loadedFile.files)