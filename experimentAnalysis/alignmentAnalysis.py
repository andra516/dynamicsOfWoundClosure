import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from shapely import geometry
from mpl_toolkits.axes_grid1 import make_axes_locatable
from matplotlib import colors, cm, patches, animation, rc, path
import os
import pickle
import sys
sys.path.insert(1, os.path.abspath(os.path.join(os.getcwd(), 'henryCode')))
from analysisUtils import all_distances, rotate_matrix, create_helpers, wrapNematicAngles

imagingDistanceScale = 123.26 / 512 ## conversion from pixel values to distances
imagingTimeScale = 2 ## images collected every 2 minutes

### These are some useful functions for defining matplotlib patches with holes in them,
# taken from https://sgillies.net/2010/04/06/painting-punctured-polygons-with-matplotlib.html
def ring_coding(ob):
    # The codes will be all "LINETO" commands, except for "MOVETO"s at the
    # beginning of each subpath
    n = len(ob.coords)
    codes = np.ones(n, dtype=path.Path.code_type) * path.Path.LINETO
    codes[0] = path.Path.MOVETO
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
    return path.Path(vertices, codes)

def construct_radial_band_polygons(woundSiteDf, t, nBands, width):
    '''
    Constructs a series of shapely.geometry.Polygons representing radial bands centered on an circualr approximation
    of the wound edge. `width` is in units of \mu m, not pixels.
    '''
    ## Construct circular approximation of wound edge by determining average radius from centroid to edge.
    woundCentroidCoords = np.array(woundSiteDf.iloc[t]['Position']).reshape((1,2))
    woundPolygon = woundSiteDf.iloc[t]['Polygon']
    woundEdgeCoords = np.array(woundPolygon.exterior.coords)
    ## calculates L2 distances between wound edge points and centroid and evaluates mean
    averageWoundRadius = np.mean(all_distances(woundCentroidCoords, woundEdgeCoords, normOrd=2))
    averageWoundPolygon = geometry.Point(woundCentroidCoords[0]).buffer(averageWoundRadius)
    
    ## now construct the radial bands by 'buffering' out from the circular approximation in steps of `width`, 
    ## and eroding previous polygons:
    polys = [averageWoundPolygon]
    radialBands = []
    for k in range(1, nBands+1):
        newPoly = averageWoundPolygon.buffer(k*width/imagingDistanceScale)
        for poly in polys[::-1]:
            newPoly = newPoly.difference(poly)
        polys.append(newPoly)
        radialBands.append(newPoly)
    
    return (averageWoundRadius, radialBands)

def get_cells_in_polygon(polygon, shapeDf):
    cellInPolygonBools = []
    for centroid in np.stack(shapeDf['Centroid'],axis=0):
        cellInPolygonBools += [polygon.contains(geometry.Point(centroid))]
    
    return shapeDf.iloc[cellInPolygonBools]

def get_quantities(quantityCode, shapeDf):
    '''
    Use once you've established shapeDf has nonzero length
    '''
    if quantityCode == 'q_{rr}':
        quantity = np.stack(shapeDf['qRelativeToWound'],axis=0)[:,0,0]
    elif quantityCode == 'q_{xx}':
        quantity = np.stack(shapeDf['q'],axis=0)[:,0,0]
    elif quantityCode == '||q||':
        qs = np.stack(shapeDf['q'],axis=0)
        quantity = np.sqrt(qs[:,0,0]**2 + qs[:,1,0]**2)
    elif quantityCode == 'phiRelativeToWound':
        qs = np.stack(shapeDf['qRelativeToWound'],axis=0)
        quantity = 1/2 * np.arctan2(qs[:,0,1], qs[:,0,0])
    elif quantityCode == 'phiRelativeToWoundRelativeToThetaDirection':
        qs = np.stack(shapeDf['qRelativeToWound'],axis=0)
        ### shift angles by pi/2 then wrap values between -pi/2 and pi/2
        quantity = wrapNematicAngles(np.pi/2+(1/2 * np.arctan2(qs[:,0,1], qs[:,0,0])))
    elif quantityCode == 'phi':
        qs = np.stack(shapeDf['q'],axis=0)
        quantity = 1/2 * np.arctan2(qs[:,0,1], qs[:,0,0])
    else:
        quantity = np.stack(shapeDf[quantityCode],axis=0)
    return quantity

def calculate_q_relative_to_wound(movieName, saveResult=False):
    '''
    This function rotates each 'q' (calculated in imaging axes basis) by angle
    theta that the cell centroid subtends to the wound edge. NaN when the wound has closed
    (i.e. when woundArea=nan)
    '''
    ioHelper = AnalysisIO()
    specifiedShapeDfPaths, _ = ioHelper.getRawDataFilePaths(datRootPath='./henryAnalysis',
                                                            specifiedMovies=[movieName],
                                                            fileType='shapeUpdated',
                                                            fileExt='.pkl')
    specifiedWoundSiteDfPaths, _ = ioHelper.getRawDataFilePaths(datRootPath='./jakeDat',
                                                                specifiedMovies=[movieName],
                                                                fileType='woundsite',
                                                                fileExt='.pkl')

    # movieName = specifiedMovies[0]
    dfPath = specifiedShapeDfPaths[0]
    woundSiteDf = pd.read_pickle(specifiedWoundSiteDfPaths[0])
    shapeDf = pd.read_pickle(specifiedShapeDfPaths[0])
    
    # ## average tissue orientation *after wound has closed* will define the PD axis for the wing for first method
    # approxClosureTime = np.argwhere(np.isnan(woundSiteDf['Area']))[0,0]+2
    # print(approxClosureTime)
    # globalAverageQ = np.mean(shapeDf[shapeDf['Time']>approxClosureTime]['q'])
    # normalisedAveragedQ = globalAverageQ/np.sqrt(globalAverageQ[0,0]**2 + globalAverageQ[1,0]**2)

    distancesToWoundEdge = []
    anglesRelativeToWoundCentre = []
    qsRelativeToWound = []

    for t in range(len(woundSiteDf)):
        woundPolygon = woundSiteDf.iloc[t]['Polygon']
        woundCentroid = np.array(woundSiteDf.iloc[t]['Position'])
        woundArea = np.array(woundSiteDf.iloc[t]['Area'])
    
        qs = [np.array(q.tolist()) for q in list(shapeDf[shapeDf['Time']==t]['q'])]

        if np.isnan(woundArea):
            ## if the wound is closed, stop calculating deviation relative to wound centre
            qsRelativeToWound += [np.nan for _ in range(len(qs))]
            anglesRelativeToWoundCentre += [np.nan for _ in range(len(qs))]
            distancesToWoundEdge += [np.nan for _ in range(len(qs))]
        else:
            ## calculating angle between vector connecting wound centroid and cell centroids first, unintuitive, i know
            cellCentroids = list(map(np.array,list(shapeDf[shapeDf['Time']==t]['Centroid'])))
            cellPosRelativeToWound = [(cellPos - woundCentroid) for cellPos in cellCentroids]
            ## separations are minimum distances from wound polygon to cell centroid.
            separations = [woundPolygon.distance(geometry.Point(cellPos)) for cellPos in cellCentroids]
            anglesRelativeToWound = [np.arctan2(cellPos[1], cellPos[0]) for cellPos in cellPosRelativeToWound]
            rotatedQs = [rotate_matrix(q, theta) for q, theta in zip(qs, anglesRelativeToWound)]

            distancesToWoundEdge += separations
            anglesRelativeToWoundCentre += anglesRelativeToWound
            qsRelativeToWound += rotatedQs

    ## now save results to shape
    shapeDf['DistanceToWoundEdge'] = distancesToWoundEdge
    shapeDf['qRelativeToWound'] = qsRelativeToWound
    shapeDf['angleToWoundCentre'] = anglesRelativeToWoundCentre

    if saveResult:
        ioHelper.saveObj(dfPath, shapeDf, delete=False)
    
    return shapeDf, woundSiteDf

def visualise_quantity(movieName, t, quantityCode, colorMapCode, vLims, runDirectory, cleanDataSet=True, saveResults=False):
    ''' For creating single frames with cells coloured according to specified quantityCode. Returns
    the figure created for later manipulation and reduced dataframe containing relevant cellular data
    for later averaging... '''
    ioHelper, cleanerHelper, plottingHelper = create_helpers()
    shapeDf = ioHelper.loadObj(f'./henryAnalysis/{movieName}/shapeUpdated{movieName}.pkl')
    dft = shapeDf[shapeDf['Time']==t]
    if cleanDataSet:
        dft = cleanerHelper.remove_boundary_cells(dft)
        dft = cleanerHelper.remove_large_aspect_polygons(dft)
        dft = cleanerHelper.remove_missegmented_polygons(dft, quantityCode='Area', quantityCutoff=1200)
    
    quantity = get_quantities(quantityCode=quantityCode, shapeDf=dft)
    figInd = 0
    fig = plt.figure(num=0, figsize=(4,4))
    ax = fig.add_subplot(111)
    ax.set_xlim([0,512])
    ax.set_ylim([0,512])
    ax.set_xticks([])
    ax.set_yticks([])
    plottingHelper.display_projected_surface_image(figAxInds=(figInd,0),
                                                   movieName=movieName,
                                                   t=t,
                                                   alpha=1)
        
    plottingHelper.plot_cells_with_heat_attribute(figAxInds=(0,0),
                                                dft=dft,
                                                attributes=quantity,
                                                vLims=vLims,
                                                alpha=1,
                                                outlineColor='black',
                                                fillColorCode=colorMapCode)

    plottingHelper.plot_cell_directors(figAxInds=(0,0),
                                    dft=dft,
                                    directorAlpha=1,
                                    color='white')
    
    fig.tight_layout()
    if saveResults:
        if runDirectory is None:
            runDirectory = ''
        fname = os.path.abspath(
                    os.path.join(os.getcwd(),
                                    'henryAnalysis',
                                    movieName,
                                    runDirectory,
                                    'frames',
                                    f'{figInd}.png')
                                    )
        ioHelper.make_directories(fname)
        fig.savefig(fname=fname,
                    transparent=False,
                    bbox_inches='tight',
                    dpi=300)
    
    return fig, dft
    
def average_quantities(quantityCode, averagingMethod, shapeDf):
    ''' 
    When averaging quantities like magnitude of q or phi, the average of cell phis is not the same
    as the average Q's phi, so you need to specify whether you average the function or take the function 
    of the average.
    '''
    if quantityCode == 'q_{rr}':
        quantities = np.stack(shapeDf['qRelativeToWound'],axis=0)[:,0,0]
        avQuantity = np.mean(quantities)
    elif quantityCode == 'q_{xx}':
        quantities = np.stack(shapeDf['q'],axis=0)[:,0,0]
        avQuantity = np.mean(quantities)
    elif quantityCode == '||q||':
        if averagingMethod == 'functionOfAverage':
            avQTensor = np.mean(shapeDf['q'],axis=0)
            avQuantity = np.sqrt(avQTensor[0,0]**2 + avQTensor[1,0]**2)
        elif averagingMethod == 'averageOfFunction':
            qs = np.stack(shapeDf['q'],axis=0)
            qMags = np.sqrt(qs[:,0,0]**2 + qs[:,1,0]**2)
            avQuantity = np.mean(qMags)
    elif quantityCode == 'phiRelativeToWound':
        if averagingMethod == 'functionOfAverage':
            avQTensor = np.mean(shapeDf['q'],axis=0)
            avQuantity = 1/2 * np.arctan2(avQTensor[1,0], avQTensor[0,0])
        elif averagingMethod == 'averageOfFunction':
            qs = np.stack(shapeDf['q'],axis=0)
            phis = 1/2 * np.arctan2(qs[:,1,0], qs[:,0,0])
            avQuantity = np.mean(phis)
    elif quantityCode == 'absPhiRelativeToWound':
        if averagingMethod == 'averageOfFunction':
            qs = np.stack(shapeDf['q'],axis=0)
            phis = 1/2 * np.arctan2(qs[:,1,0], qs[:,0,0])
            avQuantity = np.mean(np.abs(phis))
        else:
            print('uh oh')
            avQuantity=np.nan
    elif quantityCode == 'phi':
        if averagingMethod == 'functionOfAverage':
            avQ = np.mean(shapeDf['q'],axis=0)
            avQuantity = 1/2 * np.arctan2(avQ[1,0], avQ[0,0])
        elif averagingMethod == 'averageOfFunction':
            qs = np.stack(shapeDf['q'],axis=0)
            phis = 1/2 * np.arctan2(qs[:,1,0], qs[:,0,0])
            avQuantity = np.mean(phis)
    else:
        avQuantity = np.mean(shapeDf[quantityCode],axis=0)
    return avQuantity

def quantities_in_radial_bands(movieName, t, quantityCode, nBands, bandWidth):
    '''
    Function for getting all cellular quantities inside nBands radial bands of specified width
    '''
    ioHelper, cleanerHelper, _ = create_helpers()
    
    shapeDf = ioHelper.loadObj(f'./henryAnalysis/{movieName}/shapeUpdated{movieName}.pkl')
    woundSiteDf = ioHelper.loadObj(f'./jakeDat/{movieName}/woundSite{movieName}.pkl')

    dft = shapeDf[shapeDf['Time']==t]
    dft = cleanerHelper.remove_boundary_cells(dft)
    dft = cleanerHelper.remove_large_aspect_polygons(dft)
    dft = cleanerHelper.remove_missegmented_polygons(dft, quantityCode='Area', quantityCutoff=1200)

    averageRad, bands = construct_radial_band_polygons(woundSiteDf, t=t, nBands=nBands, width=bandWidth)

    quantitiesInBands = []
    
    for band in bands:
        reducedDft = get_cells_in_polygon(band, dft)
        quantities = get_quantities(quantityCode, reducedDft)
        quantitiesInBands.append(quantities)

    return bands, quantitiesInBands

def radial_band_average_time_series(movieName, quantityCode, averagingMethod, nBands, bandWidth):
    ''' 
    Function for performing radial band averages around wounds - plotting handled elsewhere.
    `bandWidth` is measured in mu m, not pixel values
    `averagingMethod` specifies whether you calculate the average Q first, then calculate e.g. phi,
    or if you calculate all phis first then the average phi.
    '''
    ioHelper, cleanerHelper, _ = create_helpers()
    
    shapeDf = ioHelper.loadObj(f'./henryAnalysis/{movieName}/shapeUpdated{movieName}.pkl')
    woundSiteDf = ioHelper.loadObj(f'./jakeDat/{movieName}/woundSite{movieName}.pkl')

    # initialAverageWoundRadius, _ = construct_radial_band_polygons(woundSiteDf, t=0, nBands=2, width=10)
    closureTime = np.argwhere(np.isnan(woundSiteDf['Area']))[0,0]
    imagingStartTime = ioHelper.get_start_time(movieName)
    timeArray = imagingStartTime + np.arange(closureTime) * imagingTimeScale

    ## At each time, find the radial bands and the average of specified quantity within these bands. Append to a list
    ## whose items are arrays containing averaged value of quantity at each time step.
    radialBandAveragesTimeSeries = np.zeros((nBands,closureTime))
    
    for t in range(closureTime):
        ### Clean data set
        dft = shapeDf[shapeDf['Time']==t]
        dft = cleanerHelper.remove_boundary_cells(dft)
        dft = cleanerHelper.remove_large_aspect_polygons(dft)
        dft = cleanerHelper.remove_missegmented_polygons(dft, quantityCode='Area', quantityCutoff=1200)

        ### Construct radial band polygons:
        averageWoundPolygon, radialBands = construct_radial_band_polygons(woundSiteDf, t, nBands=nBands, width=bandWidth)

        for radialBandInd, radialBand in enumerate(radialBands):
            reducedDft = get_cells_in_polygon(polygon=radialBand,
                                              shapeDf=dft)
            if len(reducedDft) == 0:
                print(radialBandInd, reducedDft.head())
                quantity = np.nan
                radialBandAveragesTimeSeries[radialBandInd, t] = np.nan
            else:
                avQuantity = average_quantities(quantityCode=quantityCode, averagingMethod=averagingMethod, shapeDf=reducedDft)
                radialBandAveragesTimeSeries[radialBandInd, t] = avQuantity

    return timeArray, radialBandAveragesTimeSeries

def healthy_average_time_series(movieName, quantityCode, averagingMethod, T=93):
    ''' 
    Function for performing averaging over entire frames of unwounded movies. Plotting handled elsewhere.
    `averagingMethod` specifies whether you calculate the average Q first, then calculate e.g. phi,
    or if you calculate all phis first then the average phi.
    '''
    ioHelper, cleanerHelper, _ = create_helpers()
    
    shapeDf = ioHelper.loadObj(f'./henryAnalysis/{movieName}/shapeUpdated{movieName}.pkl')
    timeArray =  np.arange(T) * imagingTimeScale

    ## At each time, find the radial bands and the average of specified quantity within these bands. Append to a list
    ## whose items are arrays containing averaged value of quantity at each time step.
    averages = np.zeros(T)
    
    for t in range(T):
        ### Clean data set
        dft = shapeDf[shapeDf['Time']==t]
        dft = cleanerHelper.remove_boundary_cells(dft)
        dft = cleanerHelper.remove_large_aspect_polygons(dft)
        dft = cleanerHelper.remove_missegmented_polygons(dft, quantityCode='Area', quantityCutoff=1200)

        ### Construct radial band polygons:
        # averageWoundPolygon, radialBands = construct_radial_band_polygons(woundSiteDf, t, nBands=nBands, width=bandWidth)

        avQuantity = average_quantities(quantityCode=quantityCode,
                                        averagingMethod=averagingMethod,
                                        shapeDf=dft)
        averages[t] = avQuantity
                            
    return timeArray, averages

def healthy_quantities(movieName, t, quantityCode):
    '''
    Function for getting all cellular quantities in frame of unwounded movie
    '''
    ioHelper, cleanerHelper, _ = create_helpers()
    
    shapeDf = ioHelper.loadObj(f'./henryAnalysis/{movieName}/shapeUpdated{movieName}.pkl')

    dft = shapeDf[shapeDf['Time']==t]
    dft = cleanerHelper.remove_boundary_cells(dft)
    dft = cleanerHelper.remove_large_aspect_polygons(dft)
    dft = cleanerHelper.remove_missegmented_polygons(dft, quantityCode='Area', quantityCutoff=1200)

    quantities = get_quantities(quantityCode, dft)
    return quantities
    


def main():
    pass
            
if __name__ == '__main__':
    main()