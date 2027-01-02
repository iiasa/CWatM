# -------------------------------------------------------------------------
# Name: Output
# Purpose: Output as timeseries, netcdf,
#
# Author:      PB
# Created:     5/08/2016
# CWatM is licensed under GNU GENERAL PUBLIC LICENSE Version 3.
# -------------------------------------------------------------------------

import difflib  # to check the closest word in settingsfile, if an error occurs
import math
import os
import string
import sys
from decimal import Decimal
from packaging import version # DF 29092026

import numpy as np
import pandas as pd
from netCDF4 import Dataset, num2date, date2num, date2index

from . import globals
from .messages import *
from cwatm.hydrological_modules.routing_reservoirs.routing_sub import *
from cwatm.management_modules.checks import *
from cwatm.management_modules.data_handling import *


class outputTssMap(object):

    """
    Main CWatM output system class handling time series and map output generation.

    This class manages all output operations for the CWatM hydrological model, including
    NetCDF map writing, time series extraction at gauge points, CSV file generation,
    and progress reporting. It handles various temporal aggregations (daily, monthly,
    annual) and spatial aggregations (point values, catchment averages/sums).

    Attributes
    ----------
    var : object
        Reference to model variable container with hydrological state variables
    model : object
        Reference to main CWatM model instance

    Notes
    -----
    The output system supports multiple output formats:
    - NetCDF maps for spatial data with temporal aggregation
    - Time series files (CSV) for gauge point data and for the outlets of lakes / reservoirs (OUT_RES<n>_...)
    - Text dumps for debugging and analysis
    - Progress monitoring for GUI integration
    
    Output timing is controlled by dateVar configuration and supports:
    - Daily outputs
    - Month-end, monthly totals, monthly averages  
    - Annual outputs with various aggregations
    - Simulation-total aggregations










    **Global variables**
    ===================================  ==========    ======================================================================  =====
    Variable [self.var]                  Type          Description                                                             Unit 
    ===================================  ==========    ======================================================================  =====
    dirshort                             Array         index of the downstream cell (-1 at pits)                               --   
    fracGlacierCover                     Array         Fraction of glacier cover in a grid cell                                %    
    meteo                                Array         store all meteo data in memeory for warm start (eg calibration)         compl
    sampleAdresses                       List          outflowpoints as 1D index                                               --   
    outpoints                            List          output points (Gauges)                                                  --   
    noOutpoints                          Number        number of output points                                                 --   
    gaugeLabel                           Dictionary    csv column / netCDF name of gauge n: G<n> or G<n>_<name> (GaugesNames)  --   
    gaugeAll                             Flag          Gauges = all: one station for the whole mask map                        bool 
    gaugeOutlets                         Dictionary    Gauges = all: outlet cells (ldd = 5) of the mask, discharge = sum       --   
    resAdresses                          Dictionary    OUT_RES<n>_: outlet cell of each water body ID of type n (key n)        --   
    resOutpoints                         Dictionary    OUT_RES<n>_: x, y of these outlets [x1, y1, x2, y2 ...] (key n)         --   
    evalCatch                            Array         indeces of a subbasin in the mask                                       --   
    catcharea                            Array         catchment area of the subbaSIN                                          m2   
    watercycle                           List          WaterCycle columns: [variable, sum type, flux/storage type]             --   
    waterbalance                         List          WaterBalance columns: watercycle + waterbalance_extra                   --   
    waterbalance_extra                   List          Soil layer and land cover columns only in WaterBalance                  --   
    waterbalanceOut                      Flag          WaterBalance output is written                                          bool 
    firstout                             Number        discharge of the first gauge                                            m3 s-
    discharge                            Array         Channel discharge                                                       m3 s-
    usepySnowClim                        Flag          Flag to use pySnowClim                                                  --   
    cellArea                             Array         Area of cell                                                            m2   
    soilcovers                           List          Land covers with soil in WaterBalance output (2, 4 with irrigation)     --   
    sum_ta1                              Array         Transpiration from soil layer 1, cell mean (WaterBalance)               m    
    sum_ta2                              Array         Transpiration from soil layer 2, cell mean (WaterBalance)               m    
    sum_ta3                              Array         Transpiration from soil layer 3, cell mean (WaterBalance)               m    
    sum_perc1to2                         Array         Percolation soil layer 1 -> 2, cell mean (WaterBalance)                 m    
    sum_perc2to3                         Array         Percolation soil layer 2 -> 3, cell mean (WaterBalance)                 m    
    sum_excess1to2                       Array         Infiltration excess layer 1 -> 2, cell mean (WaterBalance)              m    
    sum_capRise2to1                      Array         Upward flow soil layer 2 -> 1, cell mean (WaterBalance)                 m    
    sum_capRise3to2                      Array         Upward flow soil layer 3 -> 2, cell mean (WaterBalance)                 m    
    sum_capOverflowRunoff                Array         MODFLOW capillary rise overflowing layer 1 -> runoff, cell mean         m    
    pond2soil3                           Array         Seepage pond overflow into soil layer 3, cell mean (WaterBalance)       m    
    pond2soil2                           Array         Seepage pond overflow into soil layer 2, cell mean (WaterBalance)       m    
    <cover>_<term>                       Array         Soil water balance terms of a land cover, cell mean (soil_terms)        m    
    glacierAreaSnow                      Array         Snowfall on the glacier area of the cell (WaterBalance)                 m3   
    glacierAreaRain                      Array         Rain on the glacier area of the cell (WaterBalance)                     m3   
    lake_<term>                          Array         Term of the lakes (type 1, 6), cell value (WaterBalance)                m    
    res_<term>                           Array         Term of the reservoirs (all other types), cell value (WaterBalance)     m    
    res_transferIn                       Array         Water received by reservoirs from transfers (WaterBalance)              m3   
    res_transferOut                      Array         Water given by reservoirs to transfers (WaterBalance)                   m3   
    lakeInflowTransit                    Array         Water on its way into the lakes, cell value (WaterBalance)              m3   
    ===================================  ==========    ======================================================================  =====

    """

    def __init__(self, model):
        """
        Initialize CWatM output system with model reference.

        Parameters
        ----------
        model : object
            Main CWatM model instance containing variable container and configuration

        Notes
        -----
        Sets up references to model variables and configuration needed for output
        operations. The actual output configuration is handled in the initial() method.
        """
        self.var = model.var
        self.model = model

    def initial(self):
        """
        Initialize output system configuration, gauge locations, and file structures.

        This method sets up the complete output system including:
        - Processing gauge coordinates and creating sample addresses
        - Configuring catchment boundaries for area-based aggregations
        - Setting up NetCDF and time series file structures
        - Validating output variable names and timing specifications
        - Initializing progress reporting system

        Notes
        -----
        Must be called before any dynamic output operations. Processes settings
        file configuration to determine output locations, variables, and timing.
        Creates catchment delineation for gauges requiring area-based statistics.
        Validates all output variable names against available model variables.
        """

        def getlocOutpoints(out):
            """
            Extract gauge locations from output point map and convert to geographic coordinates.

            Parameters
            ----------
            out : numpy.ndarray
                1D compressed array with gauge IDs at corresponding cell locations,
                zero for non-gauge cells

            Returns
            -------
            dict
                Dictionary mapping gauge IDs to compressed array indices for fast lookup
            list
                List of x,y coordinates in model projection [x1, y1, x2, y2, ...] for all gauges

            Notes
            -----
            Converts from compressed array indices to geographic coordinates using
            mask information and cell size. Coordinates represent cell centers in
            the model's spatial reference system.
            """

            sampleAdresses = {}

            for i in np.flatnonzero(out > 0):
                if out[i] in sampleAdresses:
                    msg = "Gauge number " + str(out[i]) + " is used for more than one cell in the gauge map - only the last cell is used"
                    print_cwatm_warning(msg)
                sampleAdresses[out[i]] = i

            # coordinates in the same order as the output columns (sorted gauge numbers)
            outp = self.cellcoords([sampleAdresses[key] for key in sorted(sampleAdresses)])

            return sampleAdresses, outp


        def appendinfo(out, sec, name, type, ismap):
            """
            Configure output specifications for maps or time series based on settings.

            Parameters
            ----------
            out : dict
                Output configuration dictionary to populate with file information
            sec : str
                Settings file section name (e.g., 'OUTPUT', 'INITIAL', 'ENVIRONMENTAL')
            name : str
                Base output identifier ('_out_tss_' or '_out_map_')
            type : str
                Temporal aggregation type ('daily', 'monthly', 'annual', etc.)
            ismap : bool
                True for NetCDF map output, False for time series output

            Notes
            -----
            Creates file paths and metadata structures for each configured output.
            For maps: sets up NetCDF file paths and variable creation flags.
            For time series: sets up the CSV file paths.
            Validates output directory existence and creates error messages for
            missing paths.
            """

            key = sec.lower() + name + type
            # OUT_suffix: discharge_daily.csv -> discharge_daily_<suffix>.csv
            suffix = "_" + outSuffix[0] if outSuffix and outSuffix[0] else ""
            if key in out:
                if out[key][0] != "None":
                    i = 0
                    for var in out[key]:
                        info = []
                        if sec not in outDir:
                            msg = "Error 168: Output: \"" + key + "\" needs a line OUT_Dir in the section [" + sec + "]"
                            raise CWATMError(msg)
                        if os.path.exists(outDir[sec]):
                            if ismap:
                                info.append(os.path.join(outDir[sec], str(var) + "_" + type + suffix + ".nc"))
                                #vars(self.var)[var+"_"+type] = 0
                                # creates a var to sum/ average the results e.g. self.var.Precipitation_monthtot
                                info.append(var)
                                info.append(False)

                            else:
                                info.append(os.path.join(outDir[sec], str(var) + "_" + type + suffix + ".csv"))
                                info.append(var)
                                # third place as for maps (not used for time series)
                                info.append(True)
                        else:
                            msg = "Error 220: Checking output file path \n"
                            raise CWATMFileError(outDir[sec], msg)

                        placeholder = []
                        info.append(placeholder)
                        # type: maps create the variable on the first timestep; time series: kind of points
                        # e.g. "daily", "areasum_daily", "res2_daily"
                        info.append(type)
                        out[key][i] = info
                        i += 1


        # ------------------------------------------------------------------------------
        # if a geotif is used it can be a local map or a global
        localGauges = returnBool('GaugesLocal')
        where = "Gauges"
        outpoints = cbinding(where)

        # globals.inZero = np.zeros(maskinfo['mapC'])

        coord = cbinding(where).split()  # could be gauges, sites, lakeSites etc.
        # Gauges = all: the whole mask map; outlets = pits of the river network (last cell before the border of the mask,
        # sea or endorheic sink): discharge = sum over all outlets, catchment = whole mask
        self.var.gaugeAll = "all" in [c.lower() for c in coord]
        self.var.gaugeOutlets = {}
        if self.var.gaugeAll:
            if len(coord) > 1:
                msg = "Error 185: Gauges = all cannot be used together with other gauges: \"" + cbinding(where) + "\""
                raise CWATMError(msg)
            outlets = np.flatnonzero(self.var.lddCompress == 5)
            # one cell for the csv header and the netCDF attribute: the outlet with the largest upstream area
            main = outlets[np.argmax(self.var.UpArea[outlets])]
            self.var.sampleAdresses = {1: main}
            self.var.gaugeOutlets[1] = outlets
            self.var.outpoints = self.cellcoords([main])

        elif len(coord) % 2 == 0:
            compress_arange = np.arange(maskinfo['mapC'][0])
            arange = decompress(compress_arange).astype(int)

            # outpoints = valuecell( coord, outpoints)
            col, row = valuecell(coord, outpoints, returnmap=False)
            self.var.sampleAdresses = {}
            for i in range(len(col)):
                cell = arange[row[i], col[i]]
                if cell < 0:
                    msg = "Error 134: Coordinates: x = " + coord[i * 2] + "  y = " + coord[i * 2 + 1] + " of gauge " + str(i + 1) + " are inside the box of the mask map but on a cell outside the mask\n"
                    msg += "Please have a look at \"MaskMap\" or \"Gauges\""
                    raise CWATMError(msg)
                self.var.sampleAdresses[i + 1] = cell

            self.var.outpoints = list(map(float, coord))

        else:
            if os.path.exists(outpoints):
                outpoints = loadmap(where, local=localGauges).astype(np.int64)
                # gauges on cells outside the mask are lost when the map is compressed -> warning
                gaugemap = np.nan_to_num(np.ma.filled(loadmap(where, compress=False, local=localGauges, masked=True), 0).astype(np.float64))
                lost = np.setdiff1d(gaugemap[gaugemap > 0].astype(np.int64), outpoints[outpoints > 0])
                if lost.size > 0:
                    msg = "Gauges " + ", ".join(str(g) for g in lost) + " in \"Gauges\" are on cells outside the mask map - no output for them"
                    print_cwatm_warning(msg)
            else:
                if len(coord) == 1:
                    msg = "Error 221: Checking output-points file\n"
                else:
                    msg = "Error 129: Coordinates are not pairs\n"
                raise CWATMFileError(outpoints, msg, sname="Gauges")

            outpoints[outpoints < 0] = 0
            self.var.sampleAdresses, self.var.outpoints = getlocOutpoints(outpoints)  # for key in sorted(mydict):

        self.var.noOutpoints = len(self.var.sampleAdresses)
        # optional GaugesNames: csv column G<n>_<name>; gauges without a name keep G<n>, names without a gauge are ignored
        names = cbinding('GaugesNames').replace(',', ' ').split() if 'GaugesNames' in binding else []
        keys = sorted(self.var.sampleAdresses)
        self.var.gaugeLabel = {key: "G" + str(key) + ("_" + names[i] if i < len(names) else "") for i, key in enumerate(keys)}
        if self.var.gaugeAll:
            self.var.gaugeLabel = {1: "All"}
        # gauges as global attribute "Gauges" of the netCDF output: name, x, y (same order as the keys) and upstream area [km2]
        # (Gauges = all: area of the mask)
        gaugesNetcdf.clear()
        for i, key in enumerate(keys):
            area = np.sum(self.var.cellArea) if self.var.gaugeAll else self.var.UpArea[self.var.sampleAdresses[key]]
            gaugesNetcdf.append([self.var.gaugeLabel[key], self.var.outpoints[2 * i], self.var.outpoints[2 * i + 1], area / 1e6])

        # check if catchment area calculation is necessary (areaavg, areasum or WaterCycle output)
        calcCatch = False
        for s in filter(lambda x: "areaavg" in x, outTss.keys()):
            calcCatch = True
        for s in filter(lambda x: "areasum" in x, outTss.keys()):
            calcCatch = True
        for out in outTss.values():
            # here outTss still has the variable names (appendinfo is called later)
            if "WaterCycle" in out or "WaterBalance" in out:
                calcCatch = True

        if calcCatch:
            self.var.evalCatch = {}
            self.var.catcharea = {}
            # cells of each catchment (in increasing order) and a label 0 for each of them -> sums only over the catchment
            self.var.catchIndex = {}
            self.var.catchZero = {}

            for key in sorted(self.var.sampleAdresses):
                if self.var.gaugeAll:
                    # Gauges = all: every cell of the mask (every cell flows to one of the outlets)
                    self.var.evalCatch[key] = np.full(maskinfo['mapC'][0], key, dtype=np.int64)
                else:
                    outp = globals.inZero.copy()
                    outp[self.var.sampleAdresses[key]] = key
                    self.var.evalCatch[key] = catchment1(self.var.dirshort, outp)
                self.var.catcharea[key] = np.bincount(self.var.evalCatch[key], weights=self.var.cellArea)[key]
                self.var.catchIndex[key] = np.flatnonzero(self.var.evalCatch[key] == key)
                self.var.catchZero[key] = np.zeros(len(self.var.catchIndex[key]), dtype=np.int64)


        # for storing water cycle variable the list of variables if pulled together
        self.var.watercycle = [['precipitation_sn', 'areasum_m3', 'flux'], ['Rain', 'areasum_m3', 'flux'], ['Snow', 'areasum_m3', 'flux'],
                      ['SnowMelt','areasum_m3','flux'],['IceMelt', 'areasum_m3', 'flux'],
                      ['runoff', 'areasum_m3','flux'], ['runoff_m3','sum_m3', 'flux'],
                      ['sum_directRunoff', 'areasum_m3', 'flux'], ['sum_interflow', 'areasum_m3', 'flux'],
                      ['baseflow', 'areasum_m3', 'flux'],
                      ['totalET', 'areasum_m3', 'evap'], ['sum_actTransTotal', 'areasum_m3', 'evap'],
                      ['sum_actBareSoilEvap','areasum_m3', 'evap'], ['sum_interceptEvap', 'areasum_m3', 'evap'], ['sum_openWaterEvap', 'areasum_m3', 'evap'],
                      ['snowEvap', 'areasum_m3', 'evap'], ['EvapoChannel', 'areasum_m3', 'evap'],
                      ['actTransTotal_forest', 'areasum_m3', 'evap'], ['actTransTotal_grasslands', 'areasum_m3', 'evap'],['actTransTotal_paddy', 'areasum_m3', 'evap'], ['actTransTotal_nonpaddy', 'areasum_m3', 'evap'],

                      ['tws', 'areasum_m3', 'storage'],['totalSto','areasum_m3','storage'],
                      ['SnowCover', 'areasum_m3', 'storage'],['sum_interceptStor', 'areasum_m3', 'storage'],['sum_soil', 'areasum_m3', 'storage'],
                      # groundwater storage: with MODFLOW the storage of all layers (storGroundwater does not exist)
                      ['groundwater_storage_total' if self.var.modflow else 'storGroundwater', 'areasum_m3', 'storage'],
                      ['channelStorage', 'sum_m3', 'storage'],

                      ['discharge', 'm3s-1', 'discharge'], ['avgdischarge', 'm3s-1', 'discharge'], ['cellArea', 'sum_m3', 'area']]


        if self.var.usepySnowClim:
            temp =  [['Rain_on_snow', 'areasum_m3', 'flux'],['packwater', 'areasum_m3', 'storage'],['snowReset', 'areasum_m3', 'flux'],
                    ['snowwaterevaporation', 'areasum_m3', 'flux'],['sublimation', 'areasum_m3', 'flux'],
                    ['condensation', 'areasum_m3', 'flux'],['deposition', 'areasum_m3', 'flux'],
                    ['refrozen', 'areasum_m3', 'flux'],['snowmelt1', 'areasum_m3', 'flux']
                    ]
            self.var.watercycle.extend(temp)
        # with MODFLOW: capillary rise from MODFLOW into the soil
        if checkOption('CapillarRise') or self.var.modflow:
            temp = [['sum_capRiseFromGW','areasum_m3','flux']]
            self.var.watercycle.extend(temp)

        # Always percolation
        temp = [['sum_gwRecharge', 'areasum_m3', 'flux'], ['sum_gwRecharge2', 'areasum_m3', 'flux'],['perc3toGW_GW','areasum_m3','flux']]
        self.var.watercycle.extend(temp)
        if checkOption('preferentialFlow'):
            temp = [['prefFlow_GW','areasum_m3','flux']]
            self.var.watercycle.extend(temp)
        if self.var.includeGlaciers:
            temp = [['GlacierMelt','sum_m3','glacier'],['GlacierRain','sum_m3','glacier'],['areaGlacier','sum_m3','glacier']]
            self.var.watercycle.extend(temp)
        if checkOption('includeRunoffConcentration'):
            temp = [['gridcell_storage','areasum_m3','storage']]
            self.var .watercycle.extend(temp)
        if checkOption('inflow'):
            # inflow from outside the basin (inflow module) put into the routing during the day [m3]
            temp = [['inflowDay','sum_m3','flux']]
            self.var.watercycle.extend(temp)


        # waterbodies
        if checkOption('includeWaterBodies'):
            temp = [['lakeResStorage','sum_m3','storage'],['EvapWaterBodyM','areasum_m3','lake'],
                    ['lakeResInflowM','areasum_m3','lake'],['lakeResOutflowM','areasum_m3','lake'],
                    ['act_bigLakeResAbst','areasum_m3','lake']]
            self.var.watercycle.extend(temp)
        if checkOption('includeWaterBodies') and returnBool('useSmallLakes'):
            temp = [['smalllakeStorage','sum_m3','storage'],['smallevapWaterBody','areasum_m3','smallake']]
            self.var.watercycle.extend(temp)

        # Waterdemand
        if checkOption('includeWaterDemand'):
            temp = [['addtoevapotrans','areasum_m3','demand'],['unmet_lost','areasum_m3','demand'],['unmetDemand','areasum_m3','demand'],
                    ['act_nonIrrConsumption','areasum_m3','demand'],['act_totalIrrConsumption','areasum_m3','demand'],
                    ['act_nonpaddyConsumption','areasum_m3','demand'],['act_paddyConsumption','areasum_m3','demand'],['act_livConsumption','areasum_m3','demand'],
                    ['act_indConsumption','areasum_m3','demand'],['act_domConsumption','areasum_m3','demand'],
                    ['act_irrWithdrawal','areasum_m3','demand'],['act_nonIrrWithdrawal','areasum_m3','demand'],['act_domWithdrawal','areasum_m3','demand'],
                    ['act_indWithdrawal','areasum_m3','demand'],['act_livWithdrawal','areasum_m3','demand'],['act_SurfaceWaterAbstract','areasum_m3','demand'],
                    ['act_irrNonpaddyWithdrawal','areasum_m3','demand'],['pot_GroundwaterAbstract','areasum_m3','demand'],['nonFossilGroundwaterAbs','areasum_m3','demand'],
                    ['returnFlow','areasum_m3','demand'],
                    ['returnflowIrr','areasum_m3','demand'],['returnflowNonIrr','areasum_m3','demand'],
                    # canal leakage of reservoir command areas: m3 at the reservoir outlet (not m) -> sum_m3
                    ['leakage','sum_m3','demand']]
            self.var.watercycle.extend(temp)

        if 'sectorSourceAbstractionFractions' in option:
            if checkOption('sectorSourceAbstractionFractions'):
                temp = [['Lake_Irrigation','areasum_m3','sector'],['Lake_Industry','areasum_m3','sector'],['Lake_Livestock','areasum_m3','sector'],
                        ['Lake_Domestic','areasum_m3','sector'],['Channel_Irrigation','areasum_m3','sector'],['Channel_Domestic','areasum_m3','sector'],
                        ['Channel_Livestock','areasum_m3','sector'],['Channel_Industry','areasum_m3','sector'],['GW_Irrigation','areasum_m3','sector'],
                        ['GW_Industry','areasum_m3','sector'],['GW_Livestock','areasum_m3','sector'],['GW_Domestic','areasum_m3','sector'],
                        ['Res_Irrigation','areasum_m3','sector'],['Res_Industry','areasum_m3','sector'],['Res_Livestock','areasum_m3','sector'],
                        ['Res_Domestic','areasum_m3','sector']]
                self.var.watercycle.extend(temp)

        # Modflow
        if self.var.modflow:
            temp = [['leakageIntoGw','areasum_m3','Modflow'],['leakageIntoRunoff','areasum_m3','Modflow'],['riverbedExchangeM','areasum_m3','Modflow'],
                    ['lakebedExchangeM','areasum_m3','Modflow'],['Pumping_daily','areasum_m3','Modflow'],
                    ['modfPumpingM_actual','areasum_m3','Modflow'],['groundwater_storage_available','areasum_m3','Modflow'],
                    # exchange CWatM <-> MODFLOW (transient.py): coupling buffer, rejected recharge used as interflow,
                    # recharge exported to other groundwater basins
                    ['modflow_buffer','areasum_m3','storage'],['rejected_recharge_interflow','areasum_m3','Modflow'],
                    ['capillarUsed','areasum_m3','Modflow'],
                    ['gwRechargeExported_day','areasum_m3','Modflow']]
            # (seepageOn is set later in capillarRise.initial; modflow_seepage in transient.initial, before)
            if self.var.modflow_seepage:
                # seepage scheme (soil.py): MODFLOW outflow into the seepage pond, capillary rise from the aquifer
                temp += [['sum_seepage','areasum_m3','Modflow'],['sum_capRiseFromAquifer','areasum_m3','Modflow']]
            self.var.watercycle.extend(temp)

        # WaterBalance output = WaterCycle columns + interception (throughfall), the 3 soil layers, the soil of each
        # land cover, potential ET, snow pack (pySnowClim), precipitation on glaciers
        # (cell means, calculated in waterbalance_cellmeans only if WaterBalance is written)
        temp = [['sum_throughfall', 'areasum_m3', 'flux'],
                ['sum_w1', 'areasum_m3', 'storage'], ['sum_w2', 'areasum_m3', 'storage'], ['sum_w3', 'areasum_m3', 'storage'],
                # (sum_infiltration, sum_perc3toGW: soil land covers only, 0 for sealed and water)
                ['sum_infiltration', 'areasum_m3', 'flux'],
                ['sum_ta1', 'areasum_m3', 'flux'], ['sum_ta2', 'areasum_m3', 'flux'], ['sum_ta3', 'areasum_m3', 'flux'],
                ['sum_perc1to2', 'areasum_m3', 'flux'], ['sum_perc2to3', 'areasum_m3', 'flux'], ['sum_perc3toGW', 'areasum_m3', 'flux'],
                ['sum_excess1to2', 'areasum_m3', 'flux'], ['sum_capRise2to1', 'areasum_m3', 'flux'],
                ['sum_capRise3to2', 'areasum_m3', 'flux']]
        if self.var.modflow:
            # capillary rise from MODFLOW overflowing soil layer 1 -> direct runoff
            temp += [['sum_capOverflowRunoff', 'areasum_m3', 'flux']]
            if self.var.modflow_seepage:
                # seepage pond overflow into the soil: layer 3 and 2
                temp += [['pond2soil3', 'areasum_m3', 'flux'], ['pond2soil2', 'areasum_m3', 'flux']]
        self.var.soilcovers = self.var.coverTypes[:4] if checkOption('includeIrrigation') else self.var.coverTypes[:2]
        for cover in self.var.soilcovers:
            temp += [[cover + '_' + term, 'areasum_m3', 'storage' if term == 'soilStor' else 'flux']
                     for term in self.soil_terms()]
        # potential vs actual evapotranspiration: potential ET of the land covers (incl. irrigation losses),
        # potential transpiration (after interception evaporation), reference ET of crops and open water
        temp += [['sum_totalPotET', 'areasum_m3', 'evap'], ['sum_potTranspiration', 'areasum_m3', 'evap'],
                 ['ETRef', 'areasum_m3', 'evap'], ['EWRef', 'areasum_m3', 'evap']]
        if self.var.usepySnowClim:
            # snow pack: snow water equivalent (packwater is the other part of SnowCover)
            temp += [['snowSWE', 'areasum_m3', 'storage']]
        if self.var.includeGlaciers:
            # precipitation on the glacier area [m3] (not in the area sums, which leave out the glacier fraction)
            temp += [['glacierAreaSnow', 'sum_m3', 'glacier'], ['glacierAreaRain', 'sum_m3', 'glacier']]
        if checkOption('includeWaterBodies'):
            # lakes (lake routine: type 1, 6) and reservoirs (all other types, also not yet built: inflow = outflow)
            # separately (waterbalance_cellmeans): storage, inflow, outflow, evaporation, abstraction (cells around the
            # water body), lakebed exchange (MODFLOW), canal leakage (command areas), reservoir transfers
            for wb in ['lake', 'res']:
                temp += [[wb + '_storage', 'sum_m3', 'storage'], [wb + '_inflow', 'areasum_m3', 'lake'],
                         [wb + '_outflow', 'areasum_m3', 'lake'], [wb + '_evap', 'areasum_m3', 'lake'],
                         [wb + '_abstraction', 'areasum_m3', 'lake']]
                if self.var.modflow:
                    temp += [[wb + '_bedExchange', 'areasum_m3', 'lake']]
                if checkOption('includeWaterDemand'):
                    temp += [[wb + '_leakage', 'sum_m3', 'demand']]
            if checkOption('includeWaterDemand'):
                # abstraction taken from each water body, at its outlet [m3] (incl. canal leakage of command areas) -
                # the users (abstraction above) can be outside the catchment of a station
                temp += [['lakeResAbstOutlet', 'sum_m3', 'lake'], ['lake_abstOutlet', 'sum_m3', 'lake'],
                         ['res_abstOutlet', 'sum_m3', 'lake']]
            if checkOption('reservoir_transfers', True):
                temp += [['res_transferIn', 'sum_m3', 'lake'], ['res_transferOut', 'sum_m3', 'lake']]
            # water on its way into the lakes, in no other storage (waterbalance_cellmeans)
            temp += [['lakeInflowTransit', 'sum_m3', 'storage']]
        if self.var.modflow:
            # MODFLOW budget of each layer (transient.layer_budget): storage, flow from the same layer (lateral), from
            # the layer above / below, pumping; recharge and drain flow of layer 1; lateral flow of all layers
            for n in range(1, self.var.modflow_nlay + 1):
                name = 'gwlayer' + str(n) + '_'
                temp += [[name + 'storage', 'areasum_m3', 'storage']]
                temp += [[name + term, 'areasum_m3', 'Modflow'] for term in ['lateral', 'fromAbove', 'fromBelow', 'pumping']]
            temp += [['gwlayer1_recharge', 'areasum_m3', 'Modflow'], ['gwlayer1_drain', 'areasum_m3', 'Modflow'],
                     ['gw_lateral', 'areasum_m3', 'Modflow'],
                     # recharge moved between CWatM cells by the ModFlow grid (transient.modflow_run)
                     ['gw_rechargeMoved', 'areasum_m3', 'Modflow']]
        if checkOption('includeWaterDemand'):
            # demand (potential) vs withdrawal + unmet: total, irrigation (paddy, non-paddy), non-irrigation, sectors
            temp += [['totalWaterDemand', 'areasum_m3', 'demand'], ['irrPaddyDemand', 'areasum_m3', 'demand'],
                     ['irrNonpaddyDemand', 'areasum_m3', 'demand'], ['nonIrrDemand', 'areasum_m3', 'demand'],
                     ['domesticDemand', 'areasum_m3', 'demand'], ['industryDemand', 'areasum_m3', 'demand'],
                     ['livestockDemand', 'areasum_m3', 'demand']]
            # withdrawal -> consumption + return flow + losses per sector: paddy withdrawal, lost fossil water of
            # irrigation and non-irrigation (unmet_lost), pit latrines (to groundwater)
            # (water_demand.initial comes after this: the options, not its flags)
            def option_on(name, default=False):
                return checkOption(name) if name in option else default

            temp += [['act_irrPaddyWithdrawal', 'areasum_m3', 'demand'], ['unmet_lostirr', 'areasum_m3', 'demand']]
            if option_on('includeIndusDomesDemand', True):
                temp += [['unmet_lostNonirr', 'areasum_m3', 'demand']]
            if option_on('includePitLatrine'):
                temp += [['pitLatrinToGW', 'areasum_m3', 'demand']]
            # wastewater (includeWastewater, wastewater.py): sewer collection (m, incl. urban runoff from sealed areas),
            # collected from the non-irrigation return flow and from urban runoff (m), in treatment (m3 at the plants),
            # evaporation, export out of the model, overflow / treated water to the river (overflow points) and to
            # reservoirs (m3), reuse taken from the wastewater reservoirs (m)
            if option_on('includeWastewater') and option_on('includeIndusDomesDemand', True):
                temp += [['wwtSewerCollection', 'areasum_m3', 'demand'], ['wwtSewerCollectedBySoruce', 'areasum_m3', 'demand'],
                         ['wwtUrbanLeakage', 'areasum_m3', 'demand'], ['wwtInTreatment', 'sum_m3', 'storage'],
                         ['wwtEvap', 'sum_m3', 'demand'], ['wwtSewerExported', 'sum_m3', 'demand'],
                         ['wwtOverflowOut', 'sum_m3', 'demand'], ['wwtSentToRes', 'sum_m3', 'demand'],
                         ['act_bigLakeResAbst_wwt', 'areasum_m3', 'demand']]
            # lift areas: channel water taken in each cell (by its available channel storage) - the cells get it by their
            # demand (Lift_<sector>), so a lift area across the border of a catchment moves water between catchments
            if option_on('using_lift_areas'):
                temp += [['act_channelAbstract_Lift', 'areasum_m3', 'demand']]
            # further sources by sector (the others are WaterCycle columns): desalination, lift areas, wastewater reuse
            if option_on('sectorSourceAbstractionFractions'):
                sources = [source for source, on in [('Desal', option_on('includeDesalination')),
                                                     ('Lift', option_on('using_lift_areas')),
                                                     ('wwt', option_on('includeWastewater'))] if on]
                temp += [[source + '_' + sector, 'areasum_m3', 'sector'] for source in sources
                         for sector in ['Irrigation', 'Domestic', 'Industry', 'Livestock']]
        self.var.waterbalance_extra = temp
        # the WaterCycle columns come first -> WaterCycle output = first len(watercycle) values of WaterBalance
        self.var.waterbalance = self.var.watercycle + self.var.waterbalance_extra
        # WaterBalance needed: the values of each day are calculated for the long list (else only for WaterCycle)
        self.var.waterbalanceOut = any("WaterBalance" in out for out in outTss.values())

        # ------------------------------------------------------------------------------
        # report TSS
        # loop through all the section with output variables
        for sec in outsection:
            for type2 in outputTypTss2:
                for type in outputTypTss:
                    if type2 == "tss":
                        type = type
                    else:
                        type = type2 + "_" + type
                    appendinfo(outTss, sec, "_out_tss_",type, False)

        # report MAPs
        metaNetCDF()
        # loop through all the section with output variables
        for sec in outsection:
            # daily output, monthly total monthly average,
            for type in outputTypMap:
                # map or tss, section, type = daily, monthly ....
                appendinfo(outMap,sec, "_out_map_",type, True)

        # check if timing of output is in outputTypTss  (globals.py)
        for out in list(outTss.keys()):
            if not(out.split('_')[-1] in outputTypTss):
                msg = "Error 130: Output is not possible!\n"
                msg += "\""+out +"\" is not one of these: daily, monthend, monthtot, monthavg, annualend, annualtot, annualavg"
                raise CWATMError(msg)
            if not(out.split('_')[-2] in outputTypTss2):
                msg = "Error 131: Output is not possible!\n"
                msg += "\""+out +"\" is not one of these: TSS for point value, AreaSum for sum of area, AreaAvg for average of area"
                raise CWATMError(msg)

        # check the names of all output variables once at the start (instead of eval of the names in dynamic)
        self.outvarparsed = {}
        for out in list(outTss.values()) + list(outMap.values()):
            for entry in out:
                if entry != "None":
                    self.outvarparsed[entry[1]] = parseoutvar(entry[1])


    def pointvalue(self, map, key):
        """
        Value of gauge key: map at the gauge cell; Gauges = all: sum over all outlets of the mask (gaugeOutlets)
        """
        if key in self.var.gaugeOutlets:
            return map[self.var.gaugeOutlets[key]].sum()
        return map[self.var.sampleAdresses[key]]

    def cellcoords(self, cells):
        """
        x, y of the cell centres (model projection) of compressed cell indices: [x1, y1, x2, y2, ...]
        (used for the gauges and the outlets of the water bodies)
        """
        allpoints = np.where(maskinfo["mask"] == False)
        outp = []
        for i in cells:
            outp.append(allpoints[1][i] * maskmapAttr['cell'] + maskmapAttr['x'] + maskmapAttr['cell'] / 2)
            outp.append(maskmapAttr['y'] - allpoints[0][i] * maskmapAttr['cell'] - maskmapAttr['cell'] / 2)
        return outp

    def initial_res(self):
        """
        Points of the water body output OUT_RES<n>_<type>: the outlet cells of the water bodies of type n
        (0 = all types 1-6, 1 = lakes, 2 = reservoirs, 3 = lake and reservoir, 4, 5 = reservoir types 4, 5,
        6 = wetlands), columns R<ID> sorted by the water body ID.
        The type is the one of the map / Excel (waterBodyTyp_unchanged), also for a reservoir without
        volume which is run as a lake.
        Called after lakes_reservoirs.initial (in output.initial the water bodies are not known yet).
        No water body of type n -> warning and no output.
        """
        self.var.resAdresses = {}
        self.var.resOutpoints = {}
        for tss in list(outTss.keys()):
            kind = tss.split('_')[-2]
            if kind[:3] != "res":
                continue
            n = int(kind[3:])
            # settings key for the messages: sec_out_tss_res<n>_<type> -> OUT_RES<n>_<type> in section [SEC]
            sec = tss.split("_out_tss_")[0].upper()
            key = "OUT_" + kind.upper() + "_" + tss.split('_')[-1]
            for i in range(len(outTss[tss])):
                if outTss[tss][i] == "None":
                    continue
                if outTss[tss][i][1] in ["WaterCycle", "WaterBalance"]:
                    msg = "Error 182: Output: \"" + key + " = " + outTss[tss][i][1] + "\" in section [" + sec + "] is not possible!\n"
                    msg += "WaterCycle and WaterBalance are catchment balances (OUT_TSS_...), not values of a water body"
                    raise CWATMError(msg)
                if n not in self.var.resAdresses:
                    adresses = {}
                    if checkOption('includeWaterBodies'):
                        for cell in np.flatnonzero(self.var.waterBodyOut):
                            typ = self.var.waterBodyTyp_unchanged[cell]
                            if (n == 0 and 1 <= typ <= 6) or typ == n:
                                adresses[int(self.var.waterBodyOut[cell])] = cell
                    self.var.resAdresses[n] = dict(sorted(adresses.items()))
                    self.var.resOutpoints[n] = self.cellcoords(list(self.var.resAdresses[n].values()))
                if not self.var.resAdresses[n]:
                    msg = "Output: \"" + key + " = " + outTss[tss][i][1] + "\" in section [" + sec + "]: "
                    msg += ("no water body" if n == 0 else "no water body of type " + str(n)) + " in the model - no output"
                    print_cwatm_warning(msg)
                    outTss[tss][i] = "None"


    def soil_terms(self):
        """
        Terms of the soil water balance of each land cover in the WaterCycle output (<cover>_<term>).

        In: inWater (throughfall + snow and ice melt), irrigation, capRise (capillary rise from groundwater into the
        soil), seepage (into the seepage pond, MODFLOW); Out: transp, bareSoilEvap, openWaterEvap (paddy water,
        seepage pond), directRunoff, perc3toGW, prefFlow; storage: soilStor (3 layers, paddy water, seepage pond)
        """
        terms = ['inWater', 'irrigation', 'capRise']
        if self.var.modflow and self.var.modflow_seepage:
            terms.append('seepage')
        return terms + ['transp', 'bareSoilEvap', 'openWaterEvap', 'directRunoff', 'perc3toGW', 'prefFlow', 'soilStor']

    def waterbalance_cellmeans(self):
        """
        Cell means (weighted by the land cover fraction) of the soil layers and of the soil of each land cover, and the
        precipitation on the glacier area for the WaterBalance output - calculated only if WaterBalance is written
        (sample_watercycle).
        """
        frac = self.var.fracVegCover
        seepage = self.var.modflow and self.var.seepageOn
        # soil layers: sum over the land covers with soil
        for name in ['ta1', 'ta2', 'ta3', 'perc1to2', 'perc2to3', 'excess1to2', 'capRise2to1', 'capRise3to2',
                     'capOverflowRunoff']:
            v = getattr(self.var, name)
            vars(self.var)['sum_' + name] = frac[0] * v[0] + frac[1] * v[1] + frac[2] * v[2] + frac[3] * v[3]
        if seepage:
            self.var.pond2soil3 = globals.inZero.copy()
            for No in range(4):
                self.var.pond2soil3 += frac[No] * self.var.pondToSoil3[No]
            self.var.pond2soil2 = self.var.pond2soil - self.var.pond2soil3
        # soil of each land cover
        for No, cover in enumerate(self.var.soilcovers):
            stor = self.var.w1[No] + self.var.w2[No] + self.var.w3[No]
            if No == 2:
                stor = stor + self.var.topwater
            values = {'inWater': self.var.availWaterInfiltration[No], 'irrigation': self.var.act_irrConsumption[No],
                      'capRise': self.var.capRiseFromGW[No], 'transp': self.var.actTransTotal[No],
                      'bareSoilEvap': self.var.actBareSoilEvap[No], 'openWaterEvap': self.var.openWaterEvap[No],
                      'directRunoff': self.var.directRunoff[No], 'perc3toGW': self.var.perc3toGW[No],
                      'prefFlow': self.var.prefFlow[No], 'soilStor': stor}
            if seepage:
                values['seepage'] = self.var.seepage[No]
                values['soilStor'] = stor + self.var.seepagePond[No]
            for term in self.soil_terms():
                vars(self.var)[cover + '_' + term] = frac[No] * values[term]
        # precipitation on the glacier area [m3]
        if self.var.includeGlaciers:
            area = self.var.cellArea * self.var.fracGlacierCover
            self.var.glacierAreaSnow = self.var.Snow * area
            self.var.glacierAreaRain = self.var.Rain * area
        # lakes and reservoirs separately: type of the water body (waterBodyTypCTemp of its id) in its cells and in the
        # cells around it (waterBodyBuffer, abstraction); lake: type 1 or 6 (lake routine), reservoir: all others
        if checkOption('includeWaterBodies'):
            order = np.argsort(self.var.waterBodyID_C)
            ids, types = self.var.waterBodyID_C[order], self.var.waterBodyTypCTemp[order]

            def islake(idmap):
                if ids.size == 0:
                    return np.zeros(idmap.shape, dtype=bool)
                pos =np.minimum(np.searchsorted(ids, idmap), ids.size - 1)
                typ = np.where((idmap > 0) & (ids[pos] == idmap), types[pos], 0)
                return (typ == 1) | (typ == 6)

            lake = np.where(self.var.waterBodyID > 0, islake(self.var.waterBodyID), islake(self.var.waterBodyBuffer))
            terms = {'storage': self.var.lakeResStorage, 'inflow': self.var.lakeResInflowM,
                     'outflow': self.var.lakeResOutflowM, 'evap': self.var.EvapWaterBodyM}
            if self.var.modflow:
                terms['bedExchange'] = self.var.lakebedExchangeM
            if checkOption('includeWaterDemand'):
                terms['leakage'] = self.var.leakage
            for term, v in terms.items():
                vars(self.var)['lake_' + term] = np.where(lake, v, 0.)
                vars(self.var)['res_' + term] = np.where(lake, 0., v)
            # abstraction: around the water body (buffer) and, with command areas, in the command areas (act_ResAbst,
            # also in cells of the buffer of a lake): always from a reservoir (type 2 or 4, commandAreaOperation)
            abst = self.var.act_bigLakeResAbst
            if getattr(self.var, 'using_reservoir_command_areas', False):
                abst = abst - self.var.act_ResAbst
            self.var.lake_abstraction = np.where(lake, abst, 0.)
            self.var.res_abstraction = self.var.act_bigLakeResAbst - self.var.lake_abstraction
            # abstraction taken from each water body at its outlet [m3] (water_demand.py abstractedLakeReservoirM3C, incl.
            # canal leakage of command areas): the users (act_bigLakeResAbst) are on the cells around the water body
            # or in command areas, which can be outside the catchment of a station
            if checkOption('includeWaterDemand'):
                outlet = globals.inZero.copy()
                if hasattr(self.var, 'abstractedLakeReservoirM3C'):
                    np.put(outlet, self.var.decompress_LR, self.var.abstractedLakeReservoirM3C)
                self.var.lakeResAbstOutlet = outlet
                self.var.lake_abstOutlet = np.where(lake, outlet, 0.)
                self.var.res_abstOutlet = outlet - self.var.lake_abstOutlet
            if checkOption('reservoir_transfers', True):
                self.var.res_transferIn = self.var.reservoir_transfers_in_M3
                self.var.res_transferOut = self.var.reservoir_transfers_out_M3
            # water in transit into the lakes [m3] at the end of the day: has left the channels (or an upstream lake),
            # but is not yet in lakeResStorage
            # - the lake module takes the discharge of the cells flowing into a lake (inLakeSrc) before the kinematic
            #   wave of the substep (routing_kinematic.py): the discharge of the last substep is still on its way
            # - outflow of a lake into another lake (outLake) gets there in the next substep
            # - lakes (type 1, 6): Puls inflow (new + old) / 2 -> half of the last substep inflow is still on its way
            transit = globals.inZero.copy()
            if checkOption('includeRouting') and hasattr(self.var, 'inLakeSrc'):
                src = self.var.inLakeSrc
                transit += np.bincount(src, weights=self.var.discharge[src] * self.var.dtRouting, minlength=transit.size)
                if np.ndim(self.var.outLake):
                    transit += self.var.outLake
                typLake = (self.var.waterBodyTypCTemp == 1) | (self.var.waterBodyTypCTemp == 6)
                np.add.at(transit, self.var.decompress_LR,
                          np.where(typLake, 0.5 * self.var.lakeInflowOldC * self.var.dtRouting, 0.))
            # small lakes (lakes_res_small.py): Puls inflow (new + old) / 2 -> half of the inflow of the day is still on
            # its way; it is taken from the runoff, but not yet in smalllakeStorage
            if returnBool('useSmallLakes'):
                transit += 0.5 * self.var.smalllakeInflowOld * self.var.DtSec
            self.var.lakeInflowTransit = transit


    def dynamic(self, ef = False):
        """
        Execute dynamic output operations for current time step.

        This is the main output execution method called at each time step to:
        - Write NetCDF maps with appropriate temporal aggregation
        - Extract and accumulate time series data at gauge points
        - Handle monthly/annual aggregation and reset cycles
        - Update progress reporting for GUI and console output
        - Manage file writing for completed aggregation periods

        Parameters
        ----------
        ef : bool, optional
            Environmental flow flag indicating if processing environmental flow
            calculations, by default False

        Notes
        -----
        Processes all configured outputs based on current date and timing rules.
        Handles temporal aggregation by accumulating values and writing outputs
        at appropriate intervals (month-end, year-end, etc.). Updates progress
        displays and manages memory by resetting aggregation variables after
        writing outputs.
        """

        def firstout(map):
            """
            Extract value from the first configured output point for progress reporting.

            Parameters
            ----------
            map : numpy.ndarray
                1D compressed array containing values to sample

            Returns
            -------
            float
                Value at the first gauge location, used for console progress display

            Notes
            -----
            Used primarily for displaying discharge values during model execution
            to provide feedback on simulation progress. Always samples from the
            lowest-numbered gauge ID for consistency.
            """

            first = sorted(list(self.var.sampleAdresses))[0]
            value = self.pointvalue(map, first)
            return value

        def checkifvariableexists(name, vari, space):
            """
            Validate that requested output variable exists in model variable space.

            Parameters
            ----------
            name : str
                Context name for error reporting (output section name)
            vari : str
                Variable name to validate, may include array indexing
            space : list
                List of available variable names in model variable container

            Raises
            ------
            CWATMError
                If variable does not exist in variable space, with suggestion
                for closest matching variable name

            Notes
            -----
            Provides helpful error messages with closest variable name matches
            using difflib fuzzy string matching when requested variable is not found.
            Handles array-indexed variables by checking base variable name.
            """
            # adding expression WaterCycle and WaterBalance to space to avoid error if watercycle should be stored
            space += ["WaterCycle", "WaterBalance"]

            if not (vari in space):
                closest = difflib.get_close_matches(vari, space)
                if not closest: closest = ["- no match -"]
                msg = "Error 132: Variable \"" + vari + "\" is not defined in \""+ name+"\"\n"
                msg += "Closest variable to this name is: \"" + closest[0] + "\""
                raise CWATMError(msg)

        def catchsum(weights, key):
            """
            Sum of weights over the catchment of gauge key.

            Same result as np.bincount(self.var.evalCatch[key], weights=weights)[key] (same cells in the same
            order, starting with 0.0 -> bit-identical) but only the cells of the catchment are used.
            """
            return np.bincount(self.var.catchZero[key], weights=weights[self.var.catchIndex[key]], minlength=1)[0]

        def points(expression):
            """
            Points of a time series output: the gauges, or for OUT_RES<n>_... the outlets of the water bodies of type n
            :return: addresses {key: cell index} (sorted keys = columns), x/y list of the points, column prefix
            """
            kind = expression[4].split('_')[0]
            if kind[:3] == "res":
                n = int(kind[3:])
                return self.var.resAdresses[n], self.var.resOutpoints[n], "R"
            return self.var.sampleAdresses, self.var.outpoints, "G"

        def sample3(expression, map, daymonthyear):
            """
            Sample values at gauge points and accumulate for time series output.

            Parameters
            ----------
            expression : list
                Output configuration containing [filename, variable, format_flag, data_list, type]
            map : numpy.ndarray
                1D compressed array with values to sample at gauge locations
            daymonthyear : int
                Temporal aggregation level: 0=daily, 1=monthly, 2=annual

            Returns
            -------
            list
                Updated expression with accumulated time series data

            Notes
            -----
            Handles three types of spatial aggregation:
            - Point values: Direct sampling at gauge coordinates, or for OUT_RES<n>_... at the outlets of the
              water bodies of type n (see points)
            - Area averages: Catchment-weighted mean values
            - Area sums: Catchment-weighted total values

            Accumulates values during simulation and writes complete time series
            to a CSV file at the end of the simulation period.
            """

            #if dateVar['checked'][dateVar['currwrite'] - 1] >= daymonthyear:
            # using a list with is 1 for monthend and 2 for year end to check for execution
            value = []
            #tss.split('_')[-2]

            # if inputmap is a scalar (e.g. a variable which is 0 if an option is off) use this value for all cells
            # (skipping the time step would shift all following dates)
            if not (hasattr(map, '__len__')):
                map = map + globals.inZero

            areatype = expression[4].split('_')[0]
            if areatype in ['areaavg','areasum']:
                # weights calculated once and used for all gauges
                weights = map * self.var.cellArea
            adresses, _, prefix = points(expression)
            for key in sorted(adresses):
                if areatype in ['areaavg','areasum']:
                    # value from catchment
                    v = catchsum(weights, key)

                    if areatype == 'areaavg':
                        if self.var.catcharea[key] == 0:
                            v = 0.
                        else:
                            v = v / self.var.catcharea[key]
                else: # from single cell (gauge or outlet of a water body)
                   v = self.pointvalue(map, key) if prefix == "G" else map[adresses[key]]
                value.append(v)
            expression[3].append(value)

            if dateVar['laststep']:
                writeCsvFile(expression, daymonthyear)

            return expression

        def cyclelist(expression):
            """
            Column list of a WaterCycle or WaterBalance output (WaterBalance = WaterCycle + soil layer/land cover terms).
            """
            return self.var.waterbalance if expression[1] == "WaterBalance" else self.var.watercycle

        def sample_watercycle(expression, daymonthyear):
            """
            Sample values at gauge points and accumulate for time series output.

            Parameters
            ----------
            expression : list
                Output configuration containing [filename, variable, format_flag, data_list, type]
            daymonthyear : int
                Temporal aggregation level: 0=daily, 1=monthly, 2=annual

            Returns
            -------
            list
                Updated expression with accumulated time series data

            Notes
            -----
            Handles three types of spatial aggregation:
            - Point values: Direct sampling at gauge coordinates
            - Area averages: Catchment-weighted mean values
            - Area sums: Catchment-weighted total values

            Accumulates values during simulation and writes complete time series
            to a CSV file at the end of the simulation period.
            """

            # the values of this time step are the same for all WaterCycle/WaterBalance outputs (daily, monthtot,
            # annualtot) -> calculated only for the first one, the others use them from watercycleToday
            # (for the WaterBalance list if WaterBalance is written, WaterCycle uses the first len(watercycle) values)
            if not watercycleToday:
                if self.var.waterbalanceOut:
                    self.waterbalance_cellmeans()
                    varlist = self.var.waterbalance
                else:
                    varlist = self.var.watercycle
                keys = sorted(self.var.sampleAdresses)
                nofrac = 1 - self.var.fracGlacierCover
                # value[gauge][variable]; the weights of a variable are calculated once and used for all gauges
                value = [[] for key in keys]
                for var in varlist:
                    # a variable not computed with the chosen options (e.g. act_domWithdrawal without
                    # includeIndusDomesDemand) is written as 0
                    map = getattr(self.var, var[0], 0)
                    # if inputmap is a scalar (e.g. a variable which is 0 if an option is off) use this value for all cells
                    # (skipping the time step would shift all following dates)
                    if not (hasattr(map, '__len__')):
                        map = map + globals.inZero

                    if var[1] in ['areasum_m3']:  # value from catchment
                        if var[2] in ['demand','sector']:
                            weights = map * self.var.cellArea
                        else:
                            weights = map * self.var.cellArea * nofrac
                    elif var[1] in ['sum_m3']:  # value summed up but without  cellarea
                        weights = map
                    else:  # from single cell for discharge only
                        weights = None

                    for k, key in enumerate(keys):
                        if weights is None:
                            value[k].append(self.pointvalue(map, key))
                        else:
                            value[k].append(catchsum(weights, key))
                # end loop variables
                watercycleToday.append(value)

            if expression[1] == "WaterBalance" or not self.var.waterbalanceOut:
                expression[3].append(watercycleToday[0])
            else:
                n = len(self.var.watercycle)
                expression[3].append([v[:n] for v in watercycleToday[0]])

            if dateVar['laststep']:
               writeCsvFile(expression, daymonthyear,True)

            return expression


        def writeCsvFile(expression, daymonthyear, flagCycle = False):
            """
            Write a time series file in CSV format with date headers.

            Parameters
            ----------
            expression : list
                Output configuration with filename, variable info, and accumulated data
            daymonthyear : int
                Temporal filter level: 0=daily, 1=monthly, 2=annual

            Notes
            -----
            Creates CSV files with:
            - Comma-separated values
            - Date column in DD/MM/YYYY format
            - Human-readable headers with gauge coordinates
            - Model version and run metadata
            
            Date formatting adjusts to aggregation level (daily dates, month start
            for monthly data, year start for annual data).
            """

            outputFilename = expression[0]

            if flagCycle:
                writeFileHeaderWaterCycle(outputFilename, expression)
                # pandas resample needs real dates -> only standard calendar
                if dateVar['calendar'] not in ['standard', 'gregorian', 'proleptic_gregorian']:
                    msg = "Error 139: WaterCycle output in: \"" + outputFilename + "\" needs a standard calendar in the precipitation maps\n"
                    msg += "Calendar is: \"" + dateVar['calendar'] + "\""
                    raise CWATMError(msg)
                d0 = dateVar['dateStart']
                dates = pd.date_range(start=datetime.datetime(d0.year, d0.month, d0.day), periods=dateVar['diffdays'], freq="D")
                # reformat expression: not the best solution
                # expression: 1: timesteps 2: stations 3: 79 vars eg expression[3][211][0][78]
                #expression[3] = np.array(expression[3]).transpose(1, 0, 2)
                # DF 29092026
                expression[3] = np.array(expression[3][(dateVar['intSpin'] - 1):(dateVar['intEnd'])]).transpose(1, 0, 2)
                totals = []
                storage = []
                means = []

                # DF 29092026
                if version.parse(pd.__version__) >= version.parse("2.2.0"):
                    FREQ_MONTH = "ME"
                    FREQ_YEAR = "YE"
                else:
                    FREQ_MONTH = "M"
                    FREQ_YEAR = "Y"
                
                for k in range(len(self.var.sampleAdresses)):
                    df = pd.DataFrame(expression[3][k], index=dates)
                    if daymonthyear == 1:
                        freq = FREQ_MONTH
                    elif daymonthyear == 2:
                        freq = FREQ_YEAR
                    else:
                        freq = "D"
                    totals.append(df.resample(freq).sum())
                    storage.append(df.resample(freq).last())
                    # discharge [m3/s]: average of the month / year (not the sum of the days)
                    means.append(df.resample(freq).mean())
                
            else:
                writeFileHeaderCsv(outputFilename,expression)
            outputFile = open(outputFilename, "a")

            assert outputFile
            if len(expression[3]):
                numbervalues = len(expression[3][0])

                if flagCycle:
                    numbervalues = len(expression[3][0][0])
                    # run for watercycle and monthly or yearly
                    # per gauge one numpy array instead of iloc per value: storage variables and cellArea: last value,
                    # discharge [m3/s]: average, others: total
                    kind = np.array([var[2] for var in cyclelist(expression)])
                    islast = np.isin(kind, ["storage", "area"])
                    ismean = kind == "discharge"
                    values = [np.select([islast, ismean], [storage[k].to_numpy(), means[k].to_numpy()], totals[k].to_numpy())
                              for k in range(len(self.var.sampleAdresses))]
                    # the last month / year can end before the end of the calendar month / year:
                    # label it with the last simulated day (checkers count days from the labels)
                    labels = list(totals[0].index)
                    labels[-1] = min(labels[-1], dates[-1])
                    for i, timestamp in enumerate(labels):
                        row = timestamp.strftime('%d/%m/%Y')
                        for k in range(len(self.var.sampleAdresses)):
                            for j in range(numbervalues):
                                row += ",%13.10g" % values[k][i, j]
                        row += "\n"
                        outputFile.write(row)

                else:
                    for timestep in range(dateVar['intSpin'], dateVar['intEnd'] + 1):
                        if dateVar['checked'][timestep - dateVar['intSpin']] >= daymonthyear:
                            date1 = dateVar['dates'][timestep - 1]
                            if "month" in expression[4]:
                                date1 = date1.replace(day=1)
                            if "annual" in expression[4]:
                                date1 = date1.replace(day=1,month=1)

                            row = date1.strftime('%d/%m/%Y')
                            for i in range(numbervalues):
                                value = expression[3][timestep-1][i]
                                if isinstance(value, Decimal):
                                    row += ",1e31"
                                else:
                                    row += ",%13.10g" % value
                            row += "\n"
                            outputFile.write(row)

            outputFile.close()

        def writeFileHeaderCsv(outputFilename, expression):
            """
            Write CSV-style header with metadata and gauge coordinates.

            Parameters
            ----------
            outputFilename : str
                Full path to output CSV file
            expression : list
                Output configuration containing gauge information and metadata

            Notes
            -----
            Creates comprehensive CSV header with:
            - Model run metadata (settings file, execution time, version info)
            - Git branch and hash information for reproducibility
            - Longitude coordinates row for all gauges (or water body outlets)
            - Latitude coordinates row for all gauges (or water body outlets)
            - Column headers with gauge identifiers (G1, G2, etc.) or water body IDs (R4000006 etc.)

            Header provides all information needed to interpret time series data
            and reproduce the model run that generated the output.
            """

            outputFile = open(outputFilename, "w")
            # header
            # outputFile.write("timeseries " + self._spatialDatatype.lower() + "\n")
            header = "Timeseries," + "settingsfile: " + os.path.realpath(settingsfile[0]) + ",Runnning date: " + xtime.ctime(
                xtime.time())
            header += ",CWATM: " + versioning['exe'] + " Git-Branch:" + versioning['git']["git_branch"] + " Hash:" + versioning['git']["git_short_hash"] + " " + versioning['git']["state"]
            header += "\n"

            outputFile.write(header)

            adresses, loc, prefix = points(expression)
            xrow = "xloc"
            yrow = "yloc"
            head = "Date"
            for x in loc[::2]:
                xrow = xrow +"," + "%#.4f" % round(x, 4)
            xrow = xrow + "\n"
            for y in loc[1::2]:
                yrow = yrow +"," + "%#.4f" % round(y, 4)
            yrow = yrow + "\n"
            for key in sorted(adresses):
                head = head + "," + (self.var.gaugeLabel[key] if prefix == "G" else prefix + str(key))
            head = head + "\n"

            outputFile.write(xrow)
            outputFile.write(yrow)
            outputFile.write(head)

            outputFile.close()

        def writeFileHeaderWaterCycle(outputFilename, expression):
            """
            Write CSV-style header with metadata and gauge coordinates.

            Parameters
            ----------
            outputFilename : str
                Full path to output CSV file
            expression : list
                Output configuration containing gauge information and metadata

            Notes
            -----
            Creates comprehensive CSV header with:
            - Model run metadata (settings file, execution time, version info)
            - Git branch and hash information for reproducibility
            - Longitude coordinates row for all gauges
            - Latitude coordinates row for all gauges
            - Column headers with gauge identifiers (G1, G2, etc.)

            Header provides all information needed to interpret time series data
            and reproduce the model run that generated the output.
            """

            outputFile = open(outputFilename, "w")
            # header
            # outputFile.write("timeseries " + self._spatialDatatype.lower() + "\n")
            header = "Timeseries," + "settingsfile: " + os.path.realpath(settingsfile[0]) + ",Runnning date: " + xtime.ctime(
                xtime.time())
            header += ",CWATM: " + versioning['exe'] + " Git-Branch:" + versioning['git']["git_branch"] + " Hash:" + versioning['git']["git_short_hash"] + " " + versioning['git']["state"]
            header += "\n"

            outputFile.write(header)

            loc = self.var.outpoints
            xrow = "xloc"
            yrow = "yloc"
            head = "Date"
            varlist = cyclelist(expression)
            for x in loc[::2]:
                for i in varlist:
                    xrow = xrow + "," + "%#.4f" % round(x, 4)
            xrow = xrow + "\n"
            for y in loc[1::2]:
                for i in varlist:
                    yrow = yrow + "," + "%#.4f" % round(y, 4)
            yrow = yrow + "\n"

            for i in range(len(loc[::2])):
                for var in varlist:
                    head = head + "," + var[0] + "_" + var[1]
            head = head + "\n"

            outputFile.write(xrow)
            outputFile.write(yrow)
            outputFile.write(head)

            outputFile.close()




        # ************************************************************
        # ***** WRITING RESULTS: TIME SERIES *************************
        # ************************************************************

        # xxx=catchmenttotal(self.var.SurfaceRunForest * self.var.PixelArea, self.var.Ldd) * self.var.InvUpArea
        # self.var.Tss['DisTS'].sample(xxx)
        # self.report(self.Precipitation,cbinding('TaMaps'))


        def sample_maptotxt(expression, map):
            """
            Export spatial map data to text file for debugging and analysis.

            Parameters
            ----------
            expression : list
                Output configuration containing filename and variable information
            map : numpy.ndarray
                1D compressed array with spatial data to export

            Notes
            -----
            Creates simple text dump files with:
            - Model run metadata header
            - Variable name and cell count information
            - One value per line for all valid cells
            - Values scaled by 1000 and rounded to 3 decimal places
            
            Used primarily for total aggregation outputs and debugging
            spatial patterns. Files have .txt extension regardless of
            original output filename.
            """
            size = map.shape[0]

            outputFilename = os.path.splitext(expression[0])[0] + ".txt"
            outputFile = open(outputFilename, "w")
            outputFile.write("Map_dump " + " settingsfile: " + os.path.realpath(settingsfile[0]) + " date: " + xtime.ctime(xtime.time()) + "\n")
            outputFile.write("Parameter: " + expression[1] + "\n")
            outputFile.write("Number of cells: " + str(size) + "\n")

            for i in range(size):
                v = "%.3f\n" % round(1000. * map[i],3)
                outputFile.write(v)
            outputFile.close()

        # ************************************************************
        # ***** WRITING RESULTS: MAPS   ******************************
        # ************************************************************

        # print '----------------#'
        varname = None
        varnameCollect = []
        # water cycle values of this time step: calculated once and used for all WaterCycle outputs (daily, monthtot ...)
        watercycleToday = []
        # number of days which are summed up in the current month/year for monthavg/annualavg
        # (less than the days of the month/year if output starts in the middle of a month/year, e.g. after spin-up)
        daysWritten = max(1, dateVar['currwrite'])
        daysMonthAvg = min(dateVar['currDate'].day, daysWritten)
        daysYearAvg = min(dateVar['doy'], daysWritten)
        # maps of the types "once" and "12month": at the end of the run, or at once if only environmental flow is calculated
        writeOnceNow = dateVar['currDate'] == dateVar['dateEnd'] or (checkOption('calc_environflow') and not returnBool('calc_ef_afterRun'))
        if dateVar['curr'] >= dateVar['intSpin'] or ef:
            for map in list(outMap.keys()):
                for i in range(outMap[map].__len__()):
                    if outMap[map][i] != "None":

                        netfile = outMap[map][i][0]
                        flag = outMap[map][i][2]
                        # flag to create netcdf or to write
                        varname = outMap[map][i][1]
                        type = outMap[map][i][4]

                        # to use also variables with index from soil e.g.prefFlow[2]
                        # name and indices are checked once in initial (parseoutvar) - no eval of names from the settings file
                        checkname, index = self.outvarparsed[varname]
                        # name of the running sum: one per output (section, type, position), otherwise two outputs of the same variable add each day twice
                        varname2 = varname.replace("[", "_").replace("]", "_") + "_" + map + str(i)
                        checkifvariableexists(map,checkname, list(vars(self.var).keys()))

                        varnameCollect.append(varname2)

                        # create variable after it is checked on the first timestep
                        # creates a var to sum/ average the results e.g. self.var.Precipitation_monthtot
                        if dateVar['curr'] == dateVar['intSpin']:
                            vars(self.var)[varname2 + "_" + type] = 0

                        if map[-5:] == "daily":
                            outMap[map][i][2] = writenetcdf(netfile, varname,"", "undefined", getoutvar(self.var, checkname, index),  dateVar['currDate'],dateVar['currwrite'],
                                                            flag, True, dateVar['diffdays'])
                        if map[-8:] == "monthend":
                            if dateVar['checked'][dateVar['currwrite'] - 1]>0:
                                outMap[map][i][2] = writenetcdf(netfile, varname, "_monthend", "undefined", getoutvar(self.var, checkname, index),  dateVar['currDate'], dateVar['currMonth'],
                                                                flag,True,dateVar['diffMonth'])
                        if map[-8:] == "monthtot":
                            # sum up daily value to monthly values
                            vars(self.var)[varname2 + "_monthtot"] = vars(self.var)[varname2 + "_monthtot"] +  getoutvar(self.var, checkname, index)
                        if map[-8:] == "monthavg":
                            vars(self.var)[varname2 + "_monthavg"] = vars(self.var)[varname2 + "_monthavg"] +  getoutvar(self.var, checkname, index)

                        if map[-4:] == "once":
                            if writeOnceNow:
                                outMap[map][i][2] = writenetcdf(netfile, varname,"", "undefined", getoutvar(self.var, checkname, index),
                                                            dateVar['currDate'], dateVar['currwrite'], flag, False)
                        if map[-7:] == "12month":
                            if writeOnceNow:
                                flag1 = False # create new netcdf file
                                for j in range(12):
                                    date1 = datetime.datetime(dateVar['dateEnd'].year, j+1, 1, 0, 0)
                                    outMap[map][i][2] = writenetcdf(netfile, varname,"", "undefined", getoutvar(self.var, checkname, index)[j], date1, j+1,
                                                                    flag1, True,12)
                                    flag1 = True # now append to netcdf file

                        # if end of month is reached
                        if dateVar['checked'][dateVar['currwrite'] - 1]>0:
                            if map[-8:] == "monthtot":
                                outMap[map][i][2] = writenetcdf(netfile, varname,"_monthtot", "undefined", vars(self.var)[varname2 + "_monthtot"], dateVar['currDate'],
                                                                dateVar['currMonth'], flag, True, dateVar['diffMonth'],dateunit="months")
                            if map[-8:] == "monthavg":
                                #days = calendar.monthrange(dateVar['currDate'].year, dateVar['currDate'].month)[1]
                                avgmap = vars(self.var)[varname2 + "_monthavg"] / daysMonthAvg
                                outMap[map][i][2] = writenetcdf(netfile, varname,"_monthavg", "undefined", avgmap,dateVar['currDate'], dateVar['currMonth'],
                                                                flag, True,dateVar['diffMonth'],dateunit="months")

                        if map[-9:] == "annualend":
                            if dateVar['checked'][dateVar['currwrite'] - 1]==2:
                                outMap[map][i][2] = writenetcdf(netfile, varname,"_annualend", "undefined", getoutvar(self.var, checkname, index),  dateVar['currDate'], dateVar['currYear'],
                                                                flag,True,dateVar['diffYear'], dateunit="years")
                        if map[-9:] == "annualtot":
                            vars(self.var)[varname2 + "_annualtot"] = vars(self.var)[varname2 + "_annualtot"] + getoutvar(self.var, checkname, index)
                        if map[-9:] == "annualavg":
                            vars(self.var)[varname2 + "_annualavg"] = vars(self.var)[varname2 + "_annualavg"] + getoutvar(self.var, checkname, index)

                        if dateVar['checked'][dateVar['currwrite'] - 1]==2:
                            if map[-9:] == "annualtot":
                                    outMap[map][i][2] = writenetcdf(netfile, varname,"_annualtot", "undefined", vars(self.var)[varname2 + "_annualtot"], dateVar['currDate'], dateVar['currYear'], flag, True,
                                                                    dateVar['diffYear'], dateunit="years")
                            if map[-9:] == "annualavg":
                                        avgmap = vars(self.var)[varname2 + "_annualavg"] / daysYearAvg
                                        outMap[map][i][2] = writenetcdf(netfile, varname,"_annualavg", "undefined", avgmap, dateVar['currDate'], dateVar['currYear'], flag, True,
                                                                        dateVar['diffYear'],dateunit="years")

                        if map[-8:] == "totaltot":
                            if dateVar['curr'] >= dateVar['intSpin']:
                                vars(self.var)[varname2 + "_totaltot"] = vars(self.var)[varname2 + "_totaltot"] + getoutvar(self.var, checkname, index)
                                if dateVar['currDate'] == dateVar['dateEnd']:
                                    # at the end of simulation write this map
                                    outMap[map][i][2] = writenetcdf(netfile, varname,"_totaltot", "undefined", vars(self.var)[varname2 + "_totaltot"],
                                                                dateVar['currDate'], dateVar['currwrite'], flag, False)

                        if map[-8:] == "totalavg":
                            if dateVar['curr'] >= dateVar['intSpin']:
                                vars(self.var)[varname2 + "_totalavg"] = vars(self.var)[varname2 + "_totalavg"] + getoutvar(self.var, checkname, index) / float(dateVar['diffdays'])
                                if dateVar['currDate'] == dateVar['dateEnd']:
                                    # at the end of simulation write this map
                                    outMap[map][i][2] = writenetcdf(netfile, varname,"_totalavg", "undefined", vars(self.var)[varname2 + "_totalavg"],
                                                                    dateVar['currDate'], dateVar['currwrite'], flag, False)

                        if map[-8:] == "totalend":
                            if dateVar['currDate'] == dateVar['dateEnd']:
                                # at the end of simulation write this map
                                vars(self.var)[varname2 + "_totalend"] = getoutvar(self.var, checkname, index)
                                outMap[map][i][2] = writenetcdf(netfile, varname,"_totalend","undefined", getoutvar(self.var, checkname, index),
                                                                dateVar['currDate'], dateVar['currwrite'], flag, False)


                                # ************************************************************
        # ***** WRITING RESULTS: TIME SERIES *************************
        # ************************************************************

        self.var.firstout = firstout(self.var.discharge)

        if Flags['gui']:
            # if CWatM is started from a GUI - update the progress clock
            if hasattr(self.var, 'meteo') and hasattr(self.var.meteo, 'progress_clock'):
                # Calculate progress percentage based on dates
                total_days = dateVar['intEnd'] - dateVar['intStart'] + 1
                current_day = dateVar['curr'] - dateVar['intStart'] + 1
                progress_percent = min(100, max(0, int((current_day / total_days) * 100)))
                self.var.meteo.progress_clock.setValue(progress_percent)


        if Flags['loud']:
            print("\r%-6i %10s %10.2f     " %(dateVar['currStart'],dateVar['currDatestr'],self.var.firstout), end='')
            sys.stdout.flush()

        else:
            if not(Flags['check']):
                if (Flags['quiet']) and (not(Flags['veryquiet'])):
                    sys.stdout.write(".")
                if (not(Flags['quiet'])) and (not(Flags['veryquiet'])):
                    print("\r%d   " % dateVar['currStart'],end ='')
                    sys.stdout.flush()

        # report TSS
        for tss in list(outTss.keys()):
            for i in range(outTss[tss].__len__()):
                # loop for each variable in a section
                if outTss[tss][i] != "None":
                    varname = outTss[tss][i][1]

                    # to use also variables with index from soil e.g. prefFlow[2]
                    # name and indices are checked once in initial (parseoutvar) - no eval of names from the settings file
                    checkname, index = self.outvarparsed[varname]
                    # name of the running sum: one per output (section, type, position), otherwise two outputs of the same variable add each day twice
                    varname2 = varname.replace("[", "_").replace("]", "_") + "_" + tss + str(i)
                    checkifvariableexists(tss, checkname, list(vars(self.var).keys()))
                    varnameCollect.append(varname2)

                    if tss[-5:] == "daily":
                        if varname in ["WaterCycle", "WaterBalance"]:
                            outTss[tss][i] = sample_watercycle(outTss[tss][i], 0)
                        else:
                            outTss[tss][i] = sample3(outTss[tss][i], getoutvar(self.var, checkname, index), 0)

                    if tss[-8:] == "monthend":
                        # reporting at the end of the month:
                        outTss[tss][i] = sample3(outTss[tss][i], getoutvar(self.var, checkname, index), 1)

                    if tss[-8:] == "monthtot":
                        # Calculate monthly watercycle variables
                        if varname in ["WaterCycle", "WaterBalance"]:
                            outTss[tss][i] = sample_watercycle(outTss[tss][i], 1)
                        else:
                            # if  monthtot is not calculated it is done here
                            if (varname2 + "_monthtotTss") in vars(self.var):
                                #vars(self.var)[varname2 + "_monthtotTss"] = vars(self.var)[varname2 + "_monthtotTss"] + vars(self.var)[varname]
                                vars(self.var)[varname2 + "_monthtotTss"] = vars(self.var)[varname2 + "_monthtotTss"] + getoutvar(self.var, checkname, index)
                            else:
                                #vars(self.var)[varname2 + "_monthtotTss"] = vars(self.var)[varname]
                                vars(self.var)[varname2 + "_monthtotTss"] = 0 + getoutvar(self.var, checkname, index)
                            outTss[tss][i] = sample3(outTss[tss][i], vars(self.var)[varname2 + "_monthtotTss"], 1)

                    if tss[-8:] == "monthavg":
                        if (varname2 + "_monthavgTss") in vars(self.var):
                            vars(self.var)[varname2 + "_monthavgTss"] =  vars(self.var)[varname2 + "_monthavgTss"] + getoutvar(self.var, checkname, index)
                        else:
                            vars(self.var)[varname2 + "_monthavgTss"] = 0
                            vars(self.var)[varname2 + "_monthavgTss"] = vars(self.var)[varname2 + "_monthavgTss"] + getoutvar(self.var, checkname, index)
                        avgmap = vars(self.var)[varname2 + "_monthavgTss"] / daysMonthAvg
                        outTss[tss][i] = sample3(outTss[tss][i], avgmap, 1)

                    if tss[-9:] == "annualend":
                        # reporting at the end of the month:
                        outTss[tss][i] = sample3(outTss[tss][i], getoutvar(self.var, checkname, index), 2)

                    if tss[-9:] == "annualtot":
                        # Calculate annual watercycle variables
                        if varname in ["WaterCycle", "WaterBalance"]:
                            outTss[tss][i] = sample_watercycle(outTss[tss][i], 2)
                        else:
                            if (varname2 + "_annualtotTss") in vars(self.var):
                                vars(self.var)[varname2 + "_annualtotTss"] = vars(self.var)[varname2 + "_annualtotTss"] + getoutvar(self.var, checkname, index)
                            else:
                                vars(self.var)[varname2 + "_annualtotTss"] = 0 + getoutvar(self.var, checkname, index)
                            outTss[tss][i] = sample3(outTss[tss][i], vars(self.var)[varname2 + "_annualtotTss"], 2)

                    if tss[-9:] == "annualavg":
                        if (varname2 + "_annualavgTss") in vars(self.var):
                            vars(self.var)[varname2 + "_annualavgTss"] = vars(self.var)[varname2 + "_annualavgTss"] + getoutvar(self.var, checkname, index)
                        else:
                            vars(self.var)[varname2 + "_annualavgTss"] = 0 + getoutvar(self.var, checkname, index)
                        avgmap = vars(self.var)[varname2 + "_annualavgTss"] / daysYearAvg
                        #outTss[tss][i][0].sample2(decompress(avgmap), 2)
                        outTss[tss][i] = sample3(outTss[tss][i], avgmap, 2)

                    if tss[-8:] == "totaltot":
                        if dateVar['curr'] >= dateVar['intSpin']:
                            if (varname2 + "_totaltotTss") in vars(self.var):
                                vars(self.var)[varname2 + "_totaltotTss"] =  vars(self.var)[varname2 + "_totaltotTss"] + getoutvar(self.var, checkname, index)
                            else:
                                vars(self.var)[varname2 + "_totaltotTss"] = 0 + getoutvar(self.var, checkname, index)
                            if dateVar['currDate'] == dateVar['dateEnd']:
                                sample_maptotxt(outTss[tss][i], vars(self.var)[varname2 + "_totaltotTss"])

                    if tss[-8:] == "totalavg":
                        if dateVar['curr'] >= dateVar['intSpin']:
                            if (varname2 + "_totalavgTss") in vars(self.var):
                                vars(self.var)[varname2 + "_totalavgTss"] = vars(self.var)[varname2 + "_totalavgTss"] + getoutvar(self.var, checkname, index) / float(dateVar['diffdays'])
                            else:
                                vars(self.var)[varname2 + "_totalavgTss"] = getoutvar(self.var, checkname, index) / float(dateVar['diffdays'])
                            if dateVar['currDate'] == dateVar['dateEnd']:
                                sample_maptotxt(outTss[tss][i], vars(self.var)[varname2 + "_totalavgTss"])

        # if end of month is reached all monthly storage is set to 0
        # during spin-up currwrite is 0 -> checked[currwrite - 1] would be the last simulation day, so use 0 there
        # on the last spin-up day all storages are set to 0 -> the first written month/year has no spin-up days in it
        if dateVar['currwrite'] > 0:
            checkedToday = dateVar['checked'][dateVar['currwrite'] - 1]
        elif dateVar['curr'] == dateVar['intSpin'] - 1:
            checkedToday = 2
        else:
            checkedToday = 0
        for varname in varnameCollect:
            if checkedToday > 0:
                if (varname + "_monthtot") in vars(self.var):
                    vars(self.var)[varname + "_monthtot"] = 0
                if (varname + "_monthavg") in vars(self.var):
                    vars(self.var)[varname + "_monthavg"] = 0
                if (varname + "_monthtotTss") in vars(self.var):
                    vars(self.var)[varname + "_monthtotTss"] = 0
                if (varname + "_monthavgTss") in vars(self.var):
                    vars(self.var)[varname + "_monthavgTss"] = 0

            if checkedToday == 2:
                if (varname + "_annualtot") in vars(self.var):
                    vars(self.var)[varname + "_annualtot"] = 0
                if (varname + "_annualavg") in vars(self.var):
                    vars(self.var)[varname + "_annualavg"] = 0
                if (varname + "_annualtotTss") in vars(self.var):
                    vars(self.var)[varname + "_annualtotTss"] = 0
                for ii in range(self.var.noOutpoints):
                    if (varname + "_annualtotTss"+str(ii)) in vars(self.var):
                        vars(self.var)[varname + "_annualtotTss"+str(ii)] = 0
                if (varname + "_annualavgTss") in vars(self.var):
                    vars(self.var)[varname + "_annualavgTss"] = 0

