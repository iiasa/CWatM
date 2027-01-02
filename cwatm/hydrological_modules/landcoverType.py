# -------------------------------------------------------------------------
# Name:        Land Cover Type module
# Purpose: Land cover type management module for multi-class hydrological modeling.
# Handles spatial fractions and dynamics of different land use categories.
# Supports irrigation scheduling and land cover change over time.
#
# Author:      PB, MS, JdB, DF
# Created:     15/07/2016
# CWatM is licensed under GNU GENERAL PUBLIC LICENSE Version 3.
# -------------------------------------------------------------------------

from cwatm.management_modules.data_handling import *


class SubVar(object):
    """
    Compressed view of model.var for the cells idx.

    Used to calculate soil only where a land cover type exists. Arrays with the cell dimension last
    (and lists of them) are gathered on first access, scalars and flags are passed through.
    Assignments stay in the view; scatter() writes back row No of the soil results (names_lc)
    and the cell variables (names_cell).
    """

    def __init__(self, var, idx):
        object.__setattr__(self, '_var', var)
        object.__setattr__(self, '_idx', idx)
        object.__setattr__(self, '_n', globals.inZero.shape[0])
        object.__setattr__(self, '_c', {})

    def _sub(self, a):
        if isinstance(a, np.ndarray) and a.ndim > 0 and a.shape[-1] == self._n:
            return a[..., self._idx]
        if isinstance(a, list):
            return [self._sub(x) for x in a]
        return a

    def __getattr__(self, name):
        if name not in self._c:
            self._c[name] = self._sub(getattr(self._var, name))
        return self._c[name]

    def __setattr__(self, name, value):
        self._c[name] = value

    def scatter(self, names_lc, names_cell, No):
        for name in names_lc:
            if name in self._c:
                target = getattr(self._var, name)
                if isinstance(target, list):
                    # list of arrays per land cover (seepage scheme): copy, the array may be shared
                    full = target[No].copy()
                    full[self._idx] = self._c[name][No]
                    target[No] = full
                else:
                    target[No, self._idx] = self._c[name][No]
        for name in names_cell:
            if name in self._c:
                # copy: never write into an array which may be shared (e.g. globals.inZero)
                full = getattr(self._var, name).copy()
                full[self._idx] = self._c[name]
                setattr(self._var, name, full)


class landcoverType(object):
    """
    Land cover type management module for multi-class hydrological modeling.
    
    Orchestrates hydrological processes across different land cover types by
    managing land cover fractions, calling appropriate soil routines for each
    type, and integrating results for comprehensive water balance calculations.

      
    Attributes
    ----------
    
    var : object
        Reference to model variables object containing state variables
    model : object
        Reference to the main CWatM model instance
        
    Notes
    -----
    
    Manages six primary land cover types:
    0. Forest
    1. Grassland
    2. Irrigated paddy
    3. Irrigated non-paddy
    4. Sealed surfaces
    5. Water bodies
    
    The module handles land cover fraction dynamics, calls soil processes
    for each type, and aggregates results weighted by land cover fractions
    for pixel-scale water balance calculations.

    **Global variables**
    ===================================  ==========    ======================================================================  =====
    Variable [self.var]                  Type          Description                                                             Unit 
    ===================================  ==========    ======================================================================  =====
    modflow                              Flag          True if modflow_coupling = True in settings file                        bool 
    load_initial                         Flag          Settings initLoad holds initial conditions for variables                bool 
    compress_LR                          Array         boolean map as mask map for compressing lake/reservoir                  --   
    decompress_LR                        Array         boolean map as mask map for decompressing lake/reservoir                --   
    MtoM3C                               Array         conversion factor from m to m3 (compressed map)                         --   
    waterBodyTypTemp                     Array         waterbody temp e.g. lake, reservoir, wetlands                           --   
    maxGWCapRise                         Array         influence of capillary rise above groundwater level                     m    
    minCropKC                            Array         minimum crop factor (default 0.2)                                       --   
    minInterceptCap                      Array         minimum interception capacity per land cover type (from settings)       m    
    irrigatedArea_original               Array         Fraction of non-paddy before moveIrrFallowToNonIrr                      --   
    landcoverChangeToGW                  Array         Water of land cover stores that lost their land, to groundwater rechargem    
    fracAllCover                         Array         Sum of the fractions of all land covers                                 --   
    frac_totalnonIrr                     Array         Fraction sown with specific non-irrigated crops                         %    
    frac_totalIrr_max                    Array         Fraction sown with specific irrigated crops, maximum throughout simula  %    
    frac_totalnonIrr_max                 Array         Fraction sown with specific non-irrigated crops, maximum throughout si  %    
    GeneralCrop_Irr                      Array         Fraction of irrigated land class sown with generally representative cr  %    
    fallowIrr                            Array         Fraction of fallowed irrigated land                                     %    
    fallowIrr_max                        Array         Fraction of fallowed irrigated land, maximum throughout simulation      %    
    GeneralCrop_nonIrr                   Array         Fraction of grasslands sown with generally representative crop          %    
    fallownonIrr                         Array         Fraction of fallowed non-irrigated land                                 %    
    fallownonIrr_max                     Array         Fraction of fallowed non-irrigated land, maximum throughout simulation  %    
    availableArableLand                  Array         Fraction of land not currently planted with specific crops              %    
    sum_gwRecharge                       Array         groundwater recharge                                                    m    
    interceptStor                        Array         simulated vegetation interception storage                               m    
    lakeStorage                          Array         Storage volume of lakes                                                 m3   
    resStorage                           Array         Storage volume of reservoirs                                            m3   
    riverbedExchangeM                    Array         Flow from channel into groundwater                                      m    
    leakageIntoGw                        Array         Canal leakage leading to groundwater recharge                           m    
    leakageIntoRunoff                    Array         Canal leakage leading to runoff                                         m    
    dynamicLandcover                     Flag          If landcover changes per year or is constant                            bool 
    staticLandCoverMaps                  Flag          1=staticLandCoverMaps in settings file is True, 0=otherwise             bool 
    landcoverSum                         Array         Sum of all landcover, should be 1.0                                     %    
    totalET                              Array         Total evapotranspiration for each cell including all landcover types    m    
    sum_interceptStor                    Array         Interception storage (sum over all land cover types)                    m    
    minTopWaterLayer                     Array         minimum water level above the top soil zone (for paddy rice)            m    
    maxRootDepth                         Array         maximum root depth x soildepth_factor per land cover (4)                m    
    rootDepth                            Array         rootdepth of different layers                                           m    
    KSat1                                Array         Saturated conductivity layer 1                                          m/day
    KSat2                                Array         Saturated conductivity layer 2                                          m/day
    KSat3                                Array         Saturated conductivity layer 3                                          m/day
    alpha1                               Array         Van Genuchten parameter alpha layer1                                    --   
    alpha2                               Array         Van Genuchten parameter alpha layer2                                    --   
    alpha3                               Array         Van Genuchten parameter alpha layer3                                    --   
    lambda1                              Array         Pore size index (lambda) layer 1                                        --   
    lambda2                              Array         Pore size index (lambda) layer 2                                        --   
    lambda3                              Array         Pore size index (lambda) layer 3                                        --   
    thetas1                              Array         Saturated volumetric soil moisture content layer 1                      --   
    thetas2                              Array         Saturated volumetric soil moisture content layer 2                      --   
    thetas3                              Array         Saturated volumetric soil moisture content layer 3                      --   
    thetar1                              Array         Residual volumetric soil moisture content layer 1                       --   
    thetar2                              Array         Residual volumetric soil moisture content layer 2                       --   
    thetar3                              Array         Residual volumetric soil moisture content layer 3                       --   
    genuM1                               Array         soil: lambda / (1+ lambda)  layer1                                      --   
    genuM2                               Array         soil: lambda / (1+ lambda)  layer2                                      --   
    genuM3                               Array         soil: lambda / (1+ lambda)  layer3                                      --   
    genuInvM1                            Array         soil:1 / genuM1                                                         --   
    genuInvM2                            Array         soil:1 / genuM2                                                         --   
    genuInvM3                            Array         soil:1 / genuM3                                                         --   
    ws1                                  Array         Maximum storage capacity in layer 1                                     m    
    ws2                                  Array         Maximum storage capacity in layer 2                                     m    
    ws3                                  Array         Maximum storage capacity in layer 3                                     m    
    wres1                                Array         Residual storage capacity in layer 1                                    m    
    wres2                                Array         Residual storage capacity in layer 2                                    m    
    wres3                                Array         Residual storage capacity in layer 3                                    m    
    wrange1                              Array         maximum soil moisture (ws) - residual soil moisture (wres) layer 1      m    
    wrange2                              Array         maximum soil moisture (ws) - residual soil moisture (wres) layer 2      m    
    wrange3                              Array         maximum soil moisture (ws) - residual soil moisture (wres) layer 3      m    
    wwp1                                 Array         Soil moisture at wilting point in layer 1                               m    
    wwp2                                 Array         Soil moisture at wilting point in layer 2                               m    
    wwp3                                 Array         Soil moisture at wilting point in layer 3                               m    
    kunSatFC12                           Array         unsaturated conductivity at field capacity, between layer 1 and 2       m/day
    kunSatFC23                           Array         unsaturated conductivity at field capacity, between layer 2 and 3       m/day
    rootFraction1                        Array         fraction of the roots in soil layers 1 + 2 per land cover               --   
    ElevationStD                         Array         Standard deviation of the elevation in a cell                           m    
    arnoBetaOro                          Array         Arno beta from the orography (std. dev. of elevation), 0.01 - 1.2       --   
    arnoBeta                             Array         Arno beta: shape of the soil water capacity distribution, per cover     --   
    adjRoot                              Array         root fraction per soil layer and land cover (sum of the layers = 1)     --   
    sum_topwater                         Array         paddy water layer (flooding) x paddy fraction                           m    
    sum_soil                             Array         sum of all soil moisture in all 3 layers + topwater                     m    
    sum_w1                               Array         soil moisture layer 1, weighted by the fraction of land cover           m    
    sum_w2                               Array         soil moisture layer 2, weighted by the fraction of land cover           m    
    sum_w3                               Array         soil moisture layer 3, weighted by the fraction of land cover           m    
    totalSto                             Array         Total soil, snow, interception (+ seepage pond) storage of a cell       m    
    maxtopwater                          Array         maximum heigth of topwater                                              m    
    paddyFloodKC                         Array         Input, irrPaddy_floodKC (0.75), paddy flooded + irrigated if cropKC >   --   
    paddyMaxPerc                         Array         Input, irrPaddy_maxPercolation (0.005), max percolation flooded paddy   m/day
    nonpaddyIrrKC                        Array         Input, irrNonPaddy_minKC (0.20), non-paddy irrigated if cropKC > this   --   
    totAvlWater                          Array         Field capacity minus wilting point in soil layers 1 and 2               m    
    fracGlacierCover                     Array         Fraction of glacier cover in a grid cell                                %    
    areaGlacier                          Array         Area of glacier in a gridcell                                           m2   
    prefFlow_GW                          Array         Preferential flow to groundwater. sum_prefFlow goes either to groundwa  m    
    sum_prefFlow                         Array         Preferential flow from soil to groundwater (summed up for all land cov  m    
    sum_perc3toGW                        Array         Percolation from 3rd soil layer to groundwater (summed up for all land  m    
    perc3toGW_GW                         Array         Percolation from 3rd soil layer to groundwater. sum_perc3toGW goes eit  m    
    riverbedExchangeM3                   Array         Flow from channel into groundwater (MODFLOW)                            m3   
    lakebedExchangeM                     Array         Flow of water from lakes and reservoirs into groundwater                m    
    sum_actTransTotal                    Array         actual total transpiration  (sum over all land cover types)             m    
    sum_actBareSoilEvap                  Array         actual bare soil evaporation (sum over all land cover types)            m    
    sum_interceptEvap                    Array         interception evaporation (sum over all land cover types)                m    
    sum_runoff                           Array         Runoff above the soil, more interflow, including all landcover types    m    
    MtoM3                                Array         Coefficient to change units                                             --   
    InvCellArea                          Array         Inverse of cell area of each simulated mesh                             1 m-2
    Precipitation                        Array         Precipitation (input for the model)                                     m    
    includeGlaciers                      Flag          Include glaciers                                                        bool 
    waterBodyID                          Array         lakes/reservoirs map with a single ID for each lake/reservoir           --   
    sum_openWaterEvap                    Array         sum of open water evaporation from all different land cover types       m    
    coverTypes                           Array         land cover types - forest - grassland - irrPaddy - irrNonPaddy - water  --   
    sum_directRunoff                     Array         direct runoff from surface  (sum over all land cover types)             m    
    sum_interflow                        Array         sum of iterflow from all land cover types                               m    
    rejected_recharge_previous_day       Array         CWatM recharge not given to MODFLOW (saturated, dry cells), interflow   m    
    rejected_recharge_interflow          Array         Rejected recharge of the last MODFLOW run, added to interflow today     m    
    availWaterInfiltration               Array         quantity of water reaching the soil after interception, more snowmelt   m    
    Rain                                 Array         Precipitation less snow                                                 m    
    snowEvap                             Array         total evaporation from snow for a snow layers                           m    
    SnowCover                            Array         snow cover (sum over all layers)                                        m    
    frac_totalIrr                        Array         Fraction sown with specific irrigated crops                             %    
    soilLayers                           List          Number of soil layers                                                   --   
    soildepth                            Array         Thickness of the 3 soil layers                                          m    
    wfc1                                 Array         Soil moisture at field capacity in layer 1                              m    
    wfc2                                 Array         Soil moisture at field capacity in layer 2                              m    
    wfc3                                 Array         Soil moisture at field capacity in layer 3                              m    
    w1                                   Array         Simulated water storage in the layer 1                                  m    
    w2                                   Array         Simulated water storage in the layer 2                                  m    
    w3                                   Array         Simulated water storage in the layer 3                                  m    
    topwater                             Array         quantity of water above the soil (flooding)                             m    
    baseflow                             Array         simulated baseflow (= groundwater discharge to river)                   m    
    capriseindex                         Array         computing saturated fraction of each CWatM cells (where water table >=  --   
    soildepth12                          Array         Total thickness of layer 2 and 3                                        m    
    leakageriver_factor                  Array         river leakage factor (MODFLOW)                                          m/day
    leakagelake_factor                   Array         lake leakage factor (MODFLOW)                                           m/day
    modflow_timestep                     Array         Chosen ModFlow model timestep (1day, 7days, 30days, etc.)               day  
    wwtUrbanLeakage                      Array         Urban runoff of the sealed area collected by wastewater treatment       m    
    wwtColArea                           Array         Wastewater treatment collection area                                    --   
    urbanleak                            Array         Share of urban runoff collected by wastewater treatment                 --   
    fracVegCover                         Array         Fraction of specific land covers (0=forest, 1=grasslands, etc.)         %    
    cellArea                             Array         Area of cell                                                            m2   
    includeWastewater                    Flag          True if wastewater treatment is included                                bool 
    lakeVolumeM3C                        Array         compressed map of lake volume                                           m3   
    lakeStorageC                         Array         compressed map of lake storage                                          m3   
    reservoirStorageM3C                  Array         compressed map of reservoir storage                                     m3   
    lakeResStorageC                      Array         compressed map of lake + reservoir storage                              m3   
    lakeResStorage                       Array         lake + reservoir storage at the outlet cells                            m3   
    act_SurfaceWaterAbstract             Array         Surface water abstractions                                              m    
    readAvlChannelStorageM               Array         available channel storage minus environmental flow                      m    
    leakageCanals_M                      Array         Canal leakage                                                           m    
    includeWastewaterPits                Flag          True if pit latrines are included                                       bool 
    pitLatrinToGW                        Array         Water from pit latrines to groundwater                                  m    
    addtoevapotrans                      Array         Irrigation application loss to evaporation                              m    
    seepageOn                            Flag          True if modflow_coupling = True and modflow_seepage = True              bool 
    seepagePond                          Array         Seepage pond per land cover (max. 0.1 m x saturated share)              m    
    seepage                              Array         MODFLOW outflow not taken up by the soil, goes to the seepage pond      m    
    seepageEvap                          Array         Evaporation from the seepage pond, up to EWRef x saturated share        m    
    capRiseFromAquifer                   Array         Capillary rise from the aquifer (seepage scheme), negative recharge     m    
    sum_seepagePond                      Array         Seepage pond, cell mean of the land covers with soil                    m    
    sum_seepage                          Array         Seepage to the pond, cell mean                                          m    
    sum_seepageEvap                      Array         Evaporation from the seepage pond, cell mean                            m    
    sum_capRiseFromAquifer               Array         Capillary rise from the aquifer, cell mean                              m    
    pondOverflow                         Array         Seepage pond overflow to direct runoff (rest after the soil) per cover  m    
    over2river                           Array         Seepage pond overflow to direct runoff (rest after soil), cell mean     m    
    pondToSoil                           Array         Seepage pond overflow into the soil (layer 3, 2 up to field cap.)       m    
    pond2soil                            Array         Seepage pond overflow into the soil, cell mean (output)                 m    
    throughfall                          Array         Rain above the interception capacity per land cover                     m    
    sum_throughfall                      Array         Throughfall, sum over all land cover types                              m    
    ta1                                  Array         Transpiration from soil layer 1 per land cover                          m    
    ta2                                  Array         Transpiration from soil layer 2 per land cover                          m    
    ta3                                  Array         Transpiration from soil layer 3 per land cover                          m    
    capRise2to1                          Array         Flow layer 2 -> 1: capillary rise + overflow of GW capillary rise       m    
    capRise3to2                          Array         Flow layer 3 -> 2: capillary rise + overflow of GW capillary rise       m    
    excess1to2                           Array         Infiltration above the storage capacity of layer 1 -> layer 2           m    
    capOverflowRunoff                    Array         MODFLOW capillary rise overflowing soil layer 1 -> direct runoff        m    
    ===================================  ==========    ======================================================================  =====

    """

    def __init__(self, model):
        """
        Initialize land cover type module.
        
        Parameters
        ----------
        model : object
            CWatM model instance providing access to variables and configuration
        """
        self.var = model.var
        self.model = model

    # noinspection PyTypeChecker
    def initial(self):
        """
        Initialize land cover type fractions and parameters.
        
        Sets up spatial distributions of land cover types, irrigation fractions,
        crop parameters, and other land cover-specific characteristics required
        for hydrological process differentiation.
        
        Notes
        -----
        Initialization includes:
        - Land cover fraction maps for all types
        - Irrigation area fractions and dynamics
        - Crop coefficient parameters
        - Land cover-specific hydrological parameters
        - Temporal dynamics of land cover changes
        
        Land cover types:
        0 Forest - Natural forest areas
        1 Grasland/non irrigated land No.1
        2 Paddy irrigation No.2
        3 non-Paddy irrigation No.3
        4 Sealed area No.4
        5 Water covered area No.5

        And initialize the soil variables
        """
        self.var.riverbedExchangeM = globals.inZero.copy()
        self.var.GeneralCrop_nonIrr = globals.inZero.copy()
        self.var.GeneralCrop_Irr = globals.inZero.copy()

        self.var.frac_totalIrr = globals.inZero.copy()
        self.var.frac_totalnonIrr = globals.inZero.copy()
        # maximum over the simulation so far: from the init file for a restart (saved with includeCrops only -> no warning)
        self.var.frac_totalIrr_max = self.var.load_initial('frac_totalIrr_max', default=globals.inZero.copy(), warn=False)
        self.var.frac_totalnonIrr_max = self.var.load_initial('frac_totalnonIrr_max', default=globals.inZero.copy(), warn=False)
        self.var.fallowIrr = globals.inZero.copy()
        self.var.fallownonIrr = globals.inZero.copy()
        self.var.fallowIrr_max = globals.inZero.copy()
        self.var.fallownonIrr_max = globals.inZero.copy()

        # Fraction of cells where capillary rise occurs (used when ModFlow coupling) - from the init file, else from
        # the initial MODFLOW head (capriseindex_start, groundwater_modflow/transient.py; not set: 0)
        if self.var.modflow:
            start = getattr(self.var, 'capriseindex_start', None)
            self.var.capriseindex = self.var.load_initial(
                'capriseindex', default=globals.inZero.copy() if start is None else start.copy())
        else:
            self.var.capriseindex = globals.inZero.copy()
        self.var.leakageIntoGw = globals.inZero.copy()
        self.var.leakageIntoRunoff = globals.inZero.copy()
        # leakage of lakes and reservoirs into the groundwater (MODFLOW): stays 0 without water bodies in the mask
        self.var.lakebedExchangeM = globals.inZero.copy()
        self.var.availableArableLand = globals.inZero.copy()

        # make land cover change from year to year or fix it to 1 year
        if returnBool('dynamicLandcover'):
            self.var.dynamicLandcover = True
        else:
            self.var.dynamicLandcover = False

        self.var.staticLandCoverMaps = False
        if "staticLandCoverMaps" in option:
            self.var.staticLandCoverMaps = checkOption('staticLandCoverMaps')


        self.var.coverTypes = list(map(str.strip, cbinding("coverTypes").split(",")))
        landcoverAll = ['fracVegCover', 'interceptStor', 'availWaterInfiltration', 'interceptEvap',
                        'directRunoff', 'openWaterEvap']
        for variable in landcoverAll:
            vars(self.var)[variable] = np.tile(globals.inZero, (6, 1))

        landcoverPara = ['minInterceptCap', 'rootFraction1', 'maxRootDepth']
        # stored as list not as numpy array, because it can contain single parameters or arrays
        # list is filled with append afterwards
        for variable in landcoverPara:
            vars(self.var)[variable] = []

        # variables per land cover class (6 land cover types)
        landcoverVars = ['totAvlWater', 'cropKC', 'cropKC_landCover',
                         'totalPotET', 'potTranspiration',
                         'infiltration', 'actBareSoilEvap', 'landSurfaceRunoff', 'actTransTotal',
                         'gwRecharge','gwRecharge2', 'interflow','actualET', 'pot_irrConsumption', 'act_irrConsumption', 'irrDemand',
                         'topWaterLayer',
                         'perc3toGW', 'capRiseFromGW', 'netPercUpper', 'netPerc', 'prefFlow', 'throughfall']
     
        # for 6 landcover types
        for variable in landcoverVars:
            vars(self.var)[variable] = np.tile(globals.inZero, (6, 1))


        # for 4 landcover types with soil underneath
        landcoverVarsSoil = ['arnoBeta', 'perc1to2',
                             'perc2to3', 'theta1', 'theta2', 'theta3',
                             # fluxes of the single soil layers (soil.py, WaterBalance output)
                             'ta1', 'ta2', 'ta3', 'capRise2to1', 'capRise3to2', 'excess1to2', 'capOverflowRunoff',
                             # root zone water stress factor (soil.py)
                             'rws']
        for variable in landcoverVarsSoil:
            vars(self.var)[variable] = np.tile(globals.inZero, (4, 1))

        soilVars = ['adjRoot', 'perc', 'capRise', 'rootDepth', 'storCap']
        # For 3 soil layers and 4 landcover types
        for variable in soilVars:
            vars(self.var)[variable] = np.tile(globals.inZero, (self.var.soilLayers, 4, 1))

        # set aggregated storages to zero
        self.var.landcoverSum = ['interceptStor', 'interflow',
                                 'directRunoff', 'totalPotET', 'potTranspiration', 'availWaterInfiltration',
                                 'interceptEvap', 'infiltration', 'actBareSoilEvap', 'landSurfaceRunoff', 'actTransTotal', 
                                 'gwRecharge','gwRecharge2', 'openWaterEvap', 'capRiseFromGW', 'perc3toGW', 'prefFlow','act_irrConsumption',
                                 'throughfall']
        for variable in self.var.landcoverSum:
            vars(self.var)["sum_" + variable] = globals.inZero.copy()

        # for three soil layers
        soilVars = ['w1', 'w2', 'w3']
        for variable in soilVars:
            vars(self.var)[variable] = np.tile(globals.inZero, (4, 1))
        for variable in soilVars:
            vars(self.var)["sum_" + variable] = globals.inZero.copy()


        self.var.totalET = globals.inZero.copy()
        self.var.act_SurfaceWaterAbstract = globals.inZero.copy()
        self.var.irrigatedArea_original = globals.inZero.copy()

        # ----------------------------------------------------------
        # Load initial values and calculate basic soil parameters which are not changed in time

        # water of land cover stores that lost their land (moveLandcoverStorage) -> groundwater recharge
        self.var.landcoverChangeToGW = globals.inZero.copy()
        self.dynamic_fracIrrigation(init=True, dynamic=True)
        # warm start: land cover fractions of the saved day (init files before 2026-11 do not have them: no move)
        self.var.fracVegCoverInit = None
        if self.var.loadInit:
            fracInit = [self.var.load_initial("fracVegCover_" + c, None, warn=False) for c in self.var.coverTypes]
            if all(isinstance(f, np.ndarray) for f in fracInit):
                self.var.fracVegCoverInit = np.array(fracInit)
        i = 0
        for coverType in self.var.coverTypes:
            self.var.minInterceptCap.append(loadmap(coverType + "_minInterceptCap"))
            # init values
            if coverType in ['forest', 'grassland', 'irrPaddy', 'irrNonPaddy', 'sealed']:
                self.var.interceptStor[i] = self.var.load_initial(coverType + "_interceptStor")

            # summarize the following initial storages:
            self.var.sum_interceptStor += self.var.fracVegCover[i] * self.var.interceptStor[i]
            i += 1

        self.var.minCropKC = loadmap('minCropKC')
        self.var.minTopWaterLayer = loadmap("minTopWaterLayer")
        self.var.maxGWCapRise = loadmap("maxGWCapRise")

        soildepth_factor = loadmap('soildepth_factor')
        i = 0
        for coverType in self.var.coverTypes[:4]:
            # calculate rootdepth for each soillayer and each land cover class
            self.var.maxRootDepth.append(loadmap(coverType + "_maxRootDepth") * soildepth_factor)

            self.var.rootDepth[0][i] = self.var.soildepth[0].copy()  # depth of the first soil layer (map)
            # forest, paddy and non paddy (not grassland): layer 2 reaches down to the maximum root depth
            if coverType != 'grassland':
                # soil layer 2 = max. root depth of the land cover - first soil layer
                h1 = np.maximum(self.var.soildepth[1], self.var.maxRootDepth[i] - self.var.soildepth[0])
                # leaves at least 0.05 m for soil layer 3
                self.var.rootDepth[1][i] = np.minimum(self.var.soildepth12 - 0.05, h1)
                # soil layer 3 is minimum 0.05 m
                self.var.rootDepth[2][i] = np.maximum(0.05, self.var.soildepth12 - self.var.rootDepth[1][i])
            else:
                self.var.rootDepth[1][i] = self.var.soildepth[1].copy()
                self.var.rootDepth[2][i] = self.var.soildepth[2].copy()
            i += 1



        soilVars1 = ['KSat1', 'KSat2', 'KSat3', 'alpha1', 'alpha2', 'alpha3', 'lambda1', 'lambda2', 'lambda3',
                      'thetas1', 'thetas2', 'thetas3', 'thetar1', 'thetar2', 'thetar3']
        for variable in soilVars1:
            vars(self.var)[variable] = []

        # ksat multiplier (calibration, no limit)
        if 'ksat_fact' in binding:
            ksat_fact = loadmap('ksat_fact')
        else:
            ksat_fact = 1.

        # thetas multiplier (calibration, no limit)
        if 'thetas_fact' in binding:
            thetas_fact = loadmap('thetas_fact')
        else:
            thetas_fact = 1.

        # thetar multiplier (calibration) - limits 0.1 - 2.0
        if 'thetar_fact' in binding:
            thetar_fact = loadmap('thetar_fact')
            thetar_fact = np.maximum(0.1, np.minimum(thetar_fact, 2.0))
        else:
            thetar_fact = 1.

        i = 0
        for coverType in self.var.coverTypes[:2]:
            if i == 0:
                pre = coverType + "_"
            else:
                pre = ""
            # ksat in cm/day -> m/day
            self.var.KSat1.append(ksat_fact * (loadmap(pre + "KSat1")) / 100)
            self.var.KSat2.append(ksat_fact * (loadmap(pre + "KSat2")) / 100)
            self.var.KSat3.append(ksat_fact * (loadmap(pre + "KSat3")) / 100)
            self.var.alpha1.append((loadmap(pre + "alpha1")))
            self.var.alpha2.append((loadmap(pre + "alpha2")))
            self.var.alpha3.append((loadmap(pre + "alpha3")))
            self.var.lambda1.append((loadmap(pre + "lambda1")))
            self.var.lambda2.append((loadmap(pre + "lambda2")))
            self.var.lambda3.append((loadmap(pre + "lambda3")))
            self.var.thetas1.append(thetas_fact * (loadmap(pre + "thetas1")))
            self.var.thetas2.append(thetas_fact * (loadmap(pre + "thetas2")))
            self.var.thetas3.append(thetas_fact * (loadmap(pre + "thetas3")))
            self.var.thetar1.append(thetar_fact * (loadmap(pre + "thetar1")))
            self.var.thetar2.append(thetar_fact * (loadmap(pre + "thetar2")))
            self.var.thetar3.append(thetar_fact * (loadmap(pre + "thetar3")))
            i += 1

        # thetas must be above thetar (wrange > 0): some soil maps have thetas <= thetar (e.g. isimip 5min: 345 cells)
        for j in range(len(self.var.thetas1)):
            for thetas, thetar in ((self.var.thetas1, self.var.thetar1), (self.var.thetas2, self.var.thetar2), (self.var.thetas3, self.var.thetar3)):
                thetas[j] = np.maximum(thetas[j], thetar[j] + 0.01)



        # Van Genuchten n and m coefficients
        # GenuN1=Lambda+1
        with np.errstate(invalid='ignore', divide='ignore'):
            genuN1 = [x + 1 for x in self.var.lambda1]   # unit [-]
            genuN2 = [x + 1 for x in self.var.lambda2]
            genuN3 = [x + 1 for x in self.var.lambda3]
            # self.var.GenuM1=Lambda1/GenuN1
            self.var.genuM1 = [x / y for x, y in zip(self.var.lambda1, genuN1)]
            self.var.genuM2 = [x / y for x, y in zip(self.var.lambda2, genuN2)]
            self.var.genuM3 = [x / y for x, y in zip(self.var.lambda3, genuN3)]
            # self.var.GenuInvM1=1/self.var.GenuM1
            self.var.genuInvM1 = [1 / x for x in self.var.genuM1]
            self.var.genuInvM2 = [1 / x for x in self.var.genuM2]
            self.var.genuInvM3 = [1 / x for x in self.var.genuM3]

        soilVars2 = ['ws1', 'ws2', 'ws3', 'wres1', 'wres2', 'wres3', 'wrange1', 'wrange2', 'wrange3',
                      'wfc1', 'wfc2', 'wfc3', 'wwp1', 'wwp2', 'wwp3', 'kunSatFC12', 'kunSatFC23']
        for variable in soilVars2:
            vars(self.var)[variable] = []

        i = 0
        for coverType in self.var.coverTypes[:4]:
            j = 0
            if coverType != "forest":
                j = 1
            self.var.ws1.append(self.var.thetas1[j] * self.var.rootDepth[0][i])   # unit [m]
            self.var.ws2.append(self.var.thetas2[j] * self.var.rootDepth[1][i])
            self.var.ws3.append(self.var.thetas3[j] * self.var.rootDepth[2][i])

            # unit [m] because of rootDepth [m]
            self.var.wres1.append(self.var.thetar1[j] * self.var.rootDepth[0][i])
            self.var.wres2.append(self.var.thetar2[j] * self.var.rootDepth[1][i])
            self.var.wres3.append(self.var.thetar3[j] * self.var.rootDepth[2][i])

            self.var.wrange1.append(self.var.ws1[i] - self.var.wres1[i])   # unit [m]
            self.var.wrange2.append(self.var.ws2[i] - self.var.wres2[i])
            self.var.wrange3.append(self.var.ws3[i] - self.var.wres3[i])

            # Soil moisture at field capacity (pF2, 100 cm) [cm water slice]    # Mualem equation (van Genuchten, 1980)
            # see https://en.wikipedia.org/wiki/Water_retention_curve
            # alpha in 1/cm * cm water slice e.g. 10**4.2  around 15000 cm water slice for wilting point
            self.var.wfc1.append(self.var.wres1[i] + self.var.wrange1[i] / 
                                 ((1 + (self.var.alpha1[j] * 100) ** genuN1[j]) ** self.var.genuM1[j]))
            self.var.wfc2.append(self.var.wres2[i] + self.var.wrange2[i] / 
                                 ((1 + (self.var.alpha2[j] * 100) ** genuN2[j]) ** self.var.genuM2[j]))
            self.var.wfc3.append(self.var.wres3[i] + self.var.wrange3[i] / 
                                 ((1 + (self.var.alpha3[j] * 100) ** genuN3[j]) ** self.var.genuM3[j]))

            # Soil moisture at wilting point (pF4.2, 10**4.2 cm) [cm water slice]    
            # Mualem equation (van Genuchten, 1980)
            self.var.wwp1.append(self.var.wres1[i] + self.var.wrange1[i] / 
                                 ((1 + (self.var.alpha1[j] * (10**4.2)) ** genuN1[j]) ** self.var.genuM1[j]))   # unit [m]
            self.var.wwp2.append(self.var.wres2[i] + self.var.wrange2[i] / 
                                 ((1 + (self.var.alpha2[j] * (10**4.2)) ** genuN2[j]) ** self.var.genuM2[j]))
            self.var.wwp3.append(self.var.wres3[i] + self.var.wrange3[i] / 
                                 ((1 + (self.var.alpha3[j] * (10**4.2)) ** genuN3[j]) ** self.var.genuM3[j]))



            satTerm1FC = np.maximum(0., self.var.wfc1[i] - self.var.wres1[i]) / self.var.wrange1[i]  # unit [-]
            satTerm2FC = np.maximum(0., self.var.wfc2[i] - self.var.wres2[i]) / self.var.wrange2[i]
            satTerm3FC = np.maximum(0., self.var.wfc3[i] - self.var.wres3[i]) / self.var.wrange3[i]

            # van Genuchten, Mualem equation see 
            # https://acsess.onlinelibrary.wiley.com/doi/epdf/10.2136/sssaj2000.643843x
            # with Mualem (1976)  L = 0.5 -> np.sqrt(satTerm2FC)

            kUnSat1FC = self.var.KSat1[j] * np.sqrt(satTerm1FC) * np.square(
                1 - (1 - satTerm1FC ** self.var.genuInvM1[j]) ** self.var.genuM1[j])
            kUnSat2FC = self.var.KSat2[j] * np.sqrt(satTerm2FC) * np.square(
                1 - (1 - satTerm2FC ** self.var.genuInvM2[j]) ** self.var.genuM2[j])
            kUnSat3FC = self.var.KSat3[j] * np.sqrt(satTerm3FC) * np.square(
                1 - (1 - satTerm3FC ** self.var.genuInvM3[j]) ** self.var.genuM3[j])
            self.var.kunSatFC12.append(np.sqrt(kUnSat1FC * kUnSat2FC))
            self.var.kunSatFC23.append(np.sqrt(kUnSat2FC * kUnSat3FC))

            i += 1


        # it is better to start with a humid soil to avoid too much pumping at the begining because of
        # the irrigation demand (with MODFLOW: start between wilting point and field capacity, else wilting point)
        start_soil_humid = 0.
        if self.var.modflow:
            start_soil_humid = 0.75
            if 'start_soil_humid' in binding:
                start_soil_humid = loadmap('start_soil_humid')
            print('=> Soil moisture is filled at ', 100 * start_soil_humid, ' % at the begining')

        # Improved Arno's scheme parameters: Hageman and Gates 2003
        # arnoBeta defines the shape of soil water capacity distribution curve as a function of
        # topographic variability. b = max( (oh - o0)/(oh + omax), 0.01)
        # oh: the standard deviation of orography, o0: minimum std dev, omax: max std dev
        self.var.ElevationStD = loadmap('ElevationStD')
        self.var.arnoBetaOro = (self.var.ElevationStD - 10.0) / (self.var.ElevationStD + 1500.0)
        # for CALIBRATION
        self.var.arnoBetaOro = self.var.arnoBetaOro + loadmap('arnoBeta_add')
        self.var.arnoBetaOro = np.minimum(1.2, np.maximum(0.01, self.var.arnoBetaOro))

        # rootFrac = False in [OPTIONS]: root fraction of each layer from the layer depth
        rootFracByDepth = 'rootFrac' in option and not checkOption('rootFrac')

        i = 0
        for coverType in self.var.coverTypes[:4]:
            self.var.rootFraction1.append(loadmap(coverType + "_rootFraction1"))

            # init values
            if self.var.modflow:
                self.var.w1[i] = self.var.load_initial(coverType + "_w1", default=self.var.wwp1[i] + start_soil_humid *
                                                       (self.var.wfc1[i] - self.var.wwp1[i]))
                self.var.w2[i] = self.var.load_initial(coverType + "_w2", default=self.var.wwp2[i] + start_soil_humid *
                                                       (self.var.wfc2[i] - self.var.wwp2[i]))
                self.var.w3[i] = self.var.load_initial(coverType + "_w3", default=self.var.wwp3[i] + start_soil_humid *
                                                       (self.var.wfc3[i] - self.var.wwp3[i]))
            else:
                self.var.w1[i] = self.var.load_initial(coverType + "_w1", default=self.var.wwp1[i])
                self.var.w2[i] = self.var.load_initial(coverType + "_w2", default=self.var.wwp2[i])
                self.var.w3[i] = self.var.load_initial(coverType + "_w3", default=self.var.wwp3[i])

            self.var.arnoBeta[i] = self.var.arnoBetaOro + loadmap(coverType + "_arnoBeta")
            self.var.arnoBeta[i] = np.minimum(1.2, np.maximum(0.01, self.var.arnoBeta[i]))

            # Due to large rooting depths, the third (final) soil layer may be pushed to its minimum of 0.05 m.
            # In such a case, it may be better to turn off the root fractioning feature, as there is limited depth
            # in the third soil layer to hold water, while having a significant fraction of the rootss.
            # TODO: Extend soil depths to match maximum root depths
            
            rootFrac = np.tile(globals.inZero, (self.var.soilLayers, 1))
            fractionroot12 = self.var.rootDepth[0][i] / (self.var.rootDepth[0][i] + self.var.rootDepth[1][i])
            rootFrac[0] = fractionroot12 * self.var.rootFraction1[i]
            rootFrac[1] = (1 - fractionroot12) * self.var.rootFraction1[i]
            rootFrac[2] = 1.0 - self.var.rootFraction1[i]

            if rootFracByDepth:
                root_depth_sum = self.var.rootDepth[0][i] + self.var.rootDepth[1][i] + self.var.rootDepth[2][i]
                for layer in range(3):
                    rootFrac[layer] = self.var.rootDepth[layer][i] / root_depth_sum

            rootFracSum = np.sum(rootFrac, axis=0)

            for soilLayer in range(self.var.soilLayers):
                self.var.adjRoot[soilLayer][i] = rootFrac[soilLayer] / rootFracSum
            i += 1

        soilVars = ['w1', 'w2', 'w3']
        for variable in soilVars:
            vars(self.var)["sum_" + variable] = globals.inZero.copy()
            for No in range(4):
                vars(self.var)["sum_" + variable] += self.var.fracVegCover[No] * vars(self.var)[variable][No]

        # for paddy irrigation flooded paddy fields
        # (+ inZero: array also for the scalar default; before 2026-11-03 * inZero set the loaded water to 0)
        self.var.topwater = self.var.load_initial("topwater", default=0.) + globals.inZero
        self.var.sum_topwater = self.var.fracVegCover[2] * self.var.topwater
        self.var.sum_soil = self.var.sum_w1 + self.var.sum_w2 + self.var.sum_w3 + self.var.sum_topwater
        self.var.totalSto = self.var.SnowCover + self.var.sum_interceptStor + self.var.sum_soil
        if self.var.seepageOn:
            # MODFLOW seepage scheme (soil.py): the seepage pond is land storage (not zero after a restart)
            self.var.sum_seepagePond = globals.inZero.copy()
            for No in range(4):
                self.var.sum_seepagePond += self.var.fracVegCover[No] * self.var.seepagePond[No]
            self.var.totalSto = self.var.totalSto + self.var.sum_seepagePond

        # for maximum of topwater flooding (default = 0.05m)
        self.var.maxtopwater = 0.05
        if "irrPaddy_maxtopwater" in binding:
            self.var.maxtopwater = loadmap('irrPaddy_maxtopwater')

        # crop calendar of the irrigation (soil.py and water_demand/irrigation.py): paddy fields are flooded and
        # irrigated if cropKC > paddyFloodKC, non-paddy is irrigated if cropKC > nonpaddyIrrKC
        # (before 2026-11 fixed numbers 0.75 and 0.20 in 4 + 1 places)
        self.var.paddyFloodKC = 0.75
        if "irrPaddy_floodKC" in binding:
            self.var.paddyFloodKC = loadmap('irrPaddy_floodKC')
        # maximum percolation from soil layer 3 to groundwater of flooded paddy fields [m/day] (puddled soil, plough pan)
        # default 5 mm/day (before 2026-12 no limit: a high value, e.g. 1000, gives the old results)
        self.var.paddyMaxPerc = 0.005
        if "irrPaddy_maxPercolation" in binding:
            self.var.paddyMaxPerc = loadmap('irrPaddy_maxPercolation')
        self.var.nonpaddyIrrKC = 0.20
        if "irrNonPaddy_minKC" in binding:
            self.var.nonpaddyIrrKC = loadmap('irrNonPaddy_minKC')

        # for irrigation of non paddy -> No =3: field capacity - wilting point of soil layers 1 and 2 [m]
        totalWaterPlant1 = np.maximum(0., self.var.wfc1[3] - self.var.wwp1[3])
        totalWaterPlant2 = np.maximum(0., self.var.wfc2[3] - self.var.wwp2[3])
        self.var.totAvlWater = totalWaterPlant1 + totalWaterPlant2
    # --------------------------------------------------------------------------

    def dynamic_fracIrrigation(self, init=False, dynamic=True, move=False):
        """
        Update irrigation fractions dynamically or during initialization.
        
        Manages temporal changes in irrigation area fractions for paddy
        and non-paddy irrigation, handling both initialization and dynamic
        updates throughout model execution.
        
        Parameters
        ----------
        init : bool, optional
            Flag for initialization mode (default: False)
        dynamic : bool, optional
            Flag for dynamic update mode (default: True)
        move : bool, optional
            True: keep the water of the land cover stores when the fractions change (moveLandcoverStorage),
            not in initial, where the stores are loaded afterwards (default: False)

        Notes
        -----
        * loads the fraction of the land cover types for each year from netcdf maps (or static maps)
        * corrects grassland and forest so that the sum is 1.0
        * if used takes the glacier area from the land covers
        * without irrigation paddy and non paddy are added to grassland
        """

        # updating fracVegCover of landCover (for historical irrigation areas, done at yearly basis)
        # if first day of the year or first day of run

        # warm start: the loaded stores belong to the fractions of the saved day, not to the map fractions of the
        # first day -> their water is moved once (as in a run without stop; before 2026-11 it was not moved)
        fracStart = None
        if move and dateVar['newStart'] and self.var.fracVegCoverInit is not None:
            fracStart = self.var.fracVegCoverInit
            self.var.fracVegCoverInit = None

        if init and dynamic:
            fracOld = np.array(self.var.fracVegCover, copy=True)
            if fracStart is not None:
                fracOld = fracStart
                fracStart = None

            if self.var.staticLandCoverMaps:
                # grassland is the rest (correction below): from 0 as in initial, not from the value before - a start on
                # 1 January computed it twice and got 1 bit less in some cells than a restart (stop and go test)
                self.var.fracVegCover[1] = globals.inZero.copy()
                self.var.fracVegCover[0] = loadmap('forest_fracVegCover')
                self.var.fracVegCover[2] = loadmap('irrPaddy_fracVegCover')
                self.var.fracVegCover[3] = loadmap('irrNonPaddy_fracVegCover')
                self.var.fracVegCover[4] = loadmap('sealed_fracVegCover')
                self.var.fracVegCover[5] = loadmap('water_fracVegCover')

            else:
                if self.var.dynamicLandcover:
                    landcoverYear = dateVar['currDate']
                else:
                    landcoverYear = datetime.datetime(int(binding['fixLandcoverYear']), 1, 1)

                i = 0
                for coverType in self.var.coverTypes:
                    self.var.fracVegCover[i] = readnetcdf2('fractionLandcover', landcoverYear, useDaily="yearly",
                                                           value='frac' + coverType)
                    i += 1

                if 'static_irrigation_map' in option:
                    if checkOption('static_irrigation_map'):
                        self.var.fracVegCover[3] = loadmap('irrNonPaddy_fracVegCover')

            # for Xiaogang's agent model
            if "paddyfraction" in binding:
                self.var.fracVegCover[2] = loadmap('paddyfraction')
                self.var.fracVegCover[3] = loadmap('nonpaddyfraction')

            # correction of grassland if sum is not 1.0, then of forest (if the sum is above 1 and grassland is 0)
            fracSum = np.sum(self.var.fracVegCover, axis=0)
            self.var.fracVegCover[1] = np.maximum(0., self.var.fracVegCover[1] + 1.0 - fracSum)
            fracSum = np.sum(self.var.fracVegCover, axis=0)
            self.var.fracVegCover[0] = np.maximum(0., self.var.fracVegCover[0] + 1.0 - fracSum)
            # sealed + water + paddy + non paddy > 1 (maps that do not fit together, e.g. staticLandCoverMaps,
            # static_irrigation_map): all fractions divided by the sum - before 2026-11-03 the sum stayed > 1 and
            # these cells got more than 100 % of rain and fluxes (Bhima: 21 cells 1.33, UpperDanube 2, Ebro 1 cell 1.05)
            fracSum = np.sum(self.var.fracVegCover, axis=0)
            tooLarge = fracSum > 1.0 + 1e-6
            if np.any(tooLarge):
                self.var.fracVegCover[:] = np.where(tooLarge, self.var.fracVegCover / fracSum, self.var.fracVegCover)


            # Adjust because of Glaciers. If glaicers than glacier area should be taken from grassland
            # if there is not enough grassland than glacier are is taken from
            self.var.fracGlacierCover = 0
            if self.var.includeGlaciers:
                self.var.fracGlacierCover = globals.inZero.copy()
                if returnBool('excludeGlacierArea'):
                
                    # reading land cover year in case static land is used for other land classes
                    if self.var.dynamicLandcover:
                        landcoverYear = dateVar['currDate']
                    else:
                        landcoverYear = datetime.datetime(int(binding['fixLandcoverYear']), 1, 1) 
                        
                    # substract glacier area from sealed area first
                    # substract glacier area from grassland fraction later on
                    self.var.fracGlacierCover = readnetcdf2('fractionGlaciercover', landcoverYear, 
                                                            useDaily="yearly", value='on_area', cut=False)
                    self.var.fracGlacierCover = np.minimum(np.maximum(self.var.fracGlacierCover, 0.0), 1.0)
                    invfracGlacierCover = 1 - self.var.fracGlacierCover
                    self.var.areaGlacier = self.var.cellArea * self.var.fracGlacierCover

                    # glacier area is taken from the land cover types in this order:
                    # sealed, grassland, forest, water, irrPaddy, irrNonPaddy
                    # each land cover gives at most its own fraction, the rest is taken from the next one
                    remain = self.var.fracGlacierCover.copy()
                    for ind in [4, 1, 0, 5, 2, 3]:
                        take = np.minimum(self.var.fracVegCover[ind], remain)
                        self.var.fracVegCover[ind] = self.var.fracVegCover[ind] - take
                        remain = remain - take

                    # Fraction landcover sum has to be back to 100%
                    i = 0
                    for coverType in self.var.coverTypes:
                        value= 0
                        if i ==  1: # grassland
                            value = 1
                        self.var.fracVegCover[i] = np.where(invfracGlacierCover<0.0001, value,
                            self.var.fracVegCover[i] / invfracGlacierCover)
                        i += 1

            self.var.irrigatedArea_original = self.var.fracVegCover[3].copy()

            # if irrigation is off every fraction of paddy and non paddy irrigation is put to land dcover 'grassland'
            if not (checkOption('includeIrrigation')):
                self.var.fracVegCover[1] = (self.var.fracVegCover[1] + self.var.fracVegCover[2] + 
                                            self.var.fracVegCover[3])
                self.var.fracVegCover[2] = 0.0
                self.var.fracVegCover[3] = 0.0

            self.var.fracAllCover = np.sum(self.var.fracVegCover, axis=0)

            # keep the water of the land cover stores (not in initial: the stores are loaded afterwards)
            if move:
                self.moveLandcoverStorage(fracOld)

        if fracStart is not None:
            if self.var.includeCrops and 'moveIrrFallowToNonIrr' in option and checkOption('moveIrrFallowToNonIrr'):
                # evaporation moves the water after the fallow change of the first day (one move, as in a long run)
                self.var.fracVegCoverStart = fracStart
            else:
                self.moveLandcoverStorage(fracStart)

    def moveLandcoverStorage(self, fracOld):
        """
        Keep the water of the land cover stores when the land cover fractions change (yearly land cover maps,
        glacier area, moveIrrFallowToNonIrr).

        The stores are depths [m] per land cover, the water of a cell is fraction x depth. Land that a land cover
        loses takes its water with it. The land a land cover gains comes from all land covers that lose land, in
        proportion to their loss, and brings the mean water of that land.
        Soil: the layers have different depths per land cover (root depth), so the soil water of the moved land is
        taken as one column (w1 + w2 + w3) and put into the layers of the receiving land cover with the same
        relative water content in each layer (between residual and saturation), then mixed with the water there.
        Water of land that goes to a land cover without this store (e.g. soil -> sealed or water) and soil water
        above the saturation of the receiving column go to the groundwater recharge (landcoverChangeToGW, added to
        sum_gwRecharge in dynamic).

        Parameters
        ----------
        fracOld : numpy.ndarray
            land cover fractions (6, cells) before the change, self.var.fracVegCover holds the new ones
        """
        fracNew = self.var.fracVegCover
        loss = np.maximum(fracOld - fracNew, 0.)
        gain = np.maximum(fracNew - fracOld, 0.)
        moved = np.sum(loss, axis=0)  # land that changes its land cover (= sum of the gains)
        if not np.any(moved > 0):
            return
        toGW = globals.inZero.copy()

        # soil as one column: mean column water [m] of the land that moves (from the land covers that lose land)
        w = [self.var.w1, self.var.w2, self.var.w3]
        ws = [self.var.ws1, self.var.ws2, self.var.ws3]
        wres = [self.var.wres1, self.var.wres2, self.var.wres3]
        released = sum(loss[No] * (w[0][No] + w[1][No] + w[2][No]) for No in range(4))
        meanIn = divideValues(released, moved)
        for No in range(4):
            # only where this land cover changes: unchanged cells stay bit-identical
            changed = (loss[No] > 0) | (gain[No] > 0)
            resSum = wres[0][No] + wres[1][No] + wres[2][No]
            satSum = ws[0][No] + ws[1][No] + ws[2][No]
            # incoming column in the layers of this land cover: the same relative water content in each layer,
            # below the residual content split by the residual content, above saturation -> groundwater
            col = np.minimum(meanIn, satSum)
            toGW += np.where(changed, gain[No] * (meanIn - col), 0.)
            rel = divideValues(col - resSum, satSum - resSum)
            for k in range(3):
                inLayer = np.where(col >= resSum, wres[k][No] + rel * (ws[k][No] - wres[k][No]),
                                   divideValues(col * wres[k][No], resSum))
                water = (fracOld[No] - loss[No]) * w[k][No] + gain[No] * inLayer
                w[k][No] = np.where(changed & (fracNew[No] > 0), divideValues(water, fracNew[No]), w[k][No])
        # part of the moved land that went to land covers without soil (sealed, water)
        toGW += released - meanIn * sum(gain[No] for No in range(4))

        # stores without layers: interception, seepage pond (MODFLOW)
        stores = [(self.var.interceptStor, range(5))]
        if hasattr(self.var, 'seepagePond'):
            stores.append((self.var.seepagePond, range(4)))
        for depth, covers in stores:
            released = sum(loss[No] * depth[No] for No in covers)
            meanIn = divideValues(released, moved)
            for No in covers:
                changed = (loss[No] > 0) | (gain[No] > 0)
                water = (fracOld[No] - loss[No]) * depth[No] + gain[No] * meanIn
                depth[No] = np.where(changed & (fracNew[No] > 0), divideValues(water, fracNew[No]), depth[No])
            toGW += released - meanIn * sum(gain[No] for No in covers)

        # paddy water layer: only paddy has it, the paddy land that goes away gives its water to the groundwater
        toGW += loss[2] * self.var.topwater
        self.var.topwater = np.where((loss[2] > 0) | (gain[2] > 0),
                                     divideValues((fracOld[2] - loss[2]) * self.var.topwater, fracNew[2]),
                                     self.var.topwater)
        self.var.landcoverChangeToGW += toGW

    def lake_leakage_init(self):
        """
        Cells of the lakes and reservoirs for the lake leakage with MODFLOW (computed once, on the first day):

        * lakeOutlet: outlet cell of each water body (decompress_LR, one outlet per water body)
        * lakeCells: cells with a water body (waterBodyID > 0)
        * lakePos: for each of lakeCells the position of its water body in lakeOutlet
        * lakeArea: area of each water body [m2] (order of lakeOutlet)
        """
        self.lakeOutlet = np.asarray(self.var.decompress_LR, dtype=np.int64)
        ids = self.var.waterBodyID
        # water body ID -> position of its outlet in lakeOutlet (-1: no outlet)
        lut = np.full(int(ids.max()) + 1 if ids.size else 1, -1, dtype=np.int64)
        lut[ids[self.lakeOutlet]] = np.arange(self.lakeOutlet.size)
        pos = np.where(ids > 0, lut[np.maximum(ids, 0)], -1)
        self.lakeCells = np.flatnonzero(pos >= 0)
        self.lakePos = pos[self.lakeCells]
        self.lakeArea = np.bincount(self.lakePos, weights=self.var.cellArea[self.lakeCells],
                                    minlength=self.lakeOutlet.size)

# --------------------------------------------------------------------------

    def dynamic(self):
        """
        Execute land cover type processes for current time step.
        
        Orchestrates hydrological calculations across all land cover types,
        calling appropriate modules for each type and integrating results
        weighted by land cover fractions.
        
        Notes
        -----
        Processing sequence:
        1. Update dynamic land cover fractions if applicable
        2. Call interception module for relevant land cover types
        3. Execute snow/frost processes for each type
        4. Run soil water dynamics for each land cover type
        5. Process sealed water and open water dynamics
        6. Aggregate results weighted by land cover fractions
        7. Calculate total pixel-scale water balance components
        
        Each land cover type maintains separate state variables that
        are integrated based on their spatial fractions within each pixel.
        """

        if checkOption('includeIrrigation'):
            usecovertype = 4  # include paddy and non paddy irrigation
        else:
            usecovertype = 2   # exclude irrigation

        coverNo = 0
        # update soil (loop per each land cover type):
        for coverType in self.var.coverTypes:
            # calculate evaporation and transpiration for soil land cover types (not for sealed and water covered areas)
            if coverNo < usecovertype:
                self.model.evaporation_module.dynamic(coverType, coverNo)
            # interception for soil land cover types (without irrigation: not for paddy and non paddy, fraction 0)
            # and for sealed and water covered areas
            if coverNo < usecovertype or coverNo > 3:
                self.model.interception_module.dynamic(coverType, coverNo)
            coverNo += 1

        # -----------------------------------------------------------
        # Calculate  water available for infiltration
        # *********  WATER Demand   *************************
        # Allow Urban runoff to be collected by wastewater collection systems from sealed areas

        if self.var.includeWastewater:
            self.var.wwtUrbanLeakage = np.where(self.var.wwtColArea > 0, self.var.availWaterInfiltration[4] * self.var.urbanleak, 0.)
            self.var.availWaterInfiltration[4] -= self.var.wwtUrbanLeakage
            self.var.wwtUrbanLeakage = self.var.fracVegCover[4] * self.var.wwtUrbanLeakage
            
        self.model.waterdemand_module.dynamic()

        # Calculate soil
        coverNo = 0
        for coverType in self.var.coverTypes:
            if coverNo < usecovertype:
                # calculate soil only where the land cover type exists (fraction > 0)
                # cells without it keep their soil states (weighted with fraction 0 everywhere)
                idx = np.flatnonzero(self.var.fracVegCover[coverNo] > 0)
                if idx.size > 0.2 * globals.inZero.size:
                    # in more than 20% of the cells: full arrays are faster than gather/scatter
                    # (Bhima: forest in 37% of the cells gained nothing, the gather cost more than it saved)
                    self.model.soil_module.dynamic(coverType, coverNo)
                elif idx.size > 0:
                    soilmod = self.model.soil_module
                    sub = SubVar(self.var, idx)
                    soilmod.var = sub
                    try:
                        soilmod.dynamic(coverType, coverNo)
                    finally:
                        soilmod.var = self.var
                    sub.scatter(soilmod.WRITE_LC, soilmod.WRITE_CELL, coverNo)
            if coverNo > 3:
                # calculate for openwater and sealed area
                self.model.sealed_water_module.dynamic(coverType, coverNo)
            coverNo += 1

        # totals over land cover types and crop-specific ET (needs the soil of all land cover types)
        self.model.soil_module.dynamic_crops()

        # evaporated irrigation losses (addtoevapotrans, a depth over the cell) are part of the potential ET
        # of paddy and non paddy: split by the irrigation losses of both, as depth over the land cover fraction
        # (only with irrigation: totalPotET[2,3] is recalculated every time step in evaporation.py)
        if checkOption('includeWaterDemand') and checkOption('includeIrrigation'):
            lossPaddy = np.maximum(0., self.var.act_irrPaddyWithdrawal - self.var.act_paddyConsumption)
            lossNonpaddy = np.maximum(0., self.var.act_irrNonpaddyWithdrawal - self.var.act_nonpaddyConsumption)
            sharePaddy = divideValues(lossPaddy, lossPaddy + lossNonpaddy)
            self.var.totalPotET[2] += divideValues(sharePaddy * self.var.addtoevapotrans, self.var.fracVegCover[2])
            self.var.totalPotET[3] += divideValues((1 - sharePaddy) * self.var.addtoevapotrans, self.var.fracVegCover[3])


        # aggregated variables by fraction of land cover
        # only land covers which exist somewhere (fraction 0 everywhere adds 0: e.g. paddy and non paddy without
        # irrigation); checked every day, the fractions may change (land cover maps, moveIrrFallowToNonIrr)
        coversAll = [No for No in range(6) if np.any(self.var.fracVegCover[No])]
        coversSoil = [No for No in coversAll if No < 4]
        for variable in self.var.landcoverSum:
            vars(self.var)["sum_" + variable] = globals.inZero.copy()
            for No in coversAll:
                vars(self.var)["sum_" + variable] += self.var.fracVegCover[No] * vars(self.var)[variable][No]

        # recharge which MODFLOW did not get in its last run (saturated or dry ModFlow cells, groundwater_modflow/
        # transient.py) goes to interflow on the next days - before 2026-10-11 it was lost. Kept for
        # runoff_concentration.py, which runs after MODFLOW (rejected_recharge_previous_day is then the new value)
        if self.var.modflow:
            self.var.rejected_recharge_interflow = self.var.rejected_recharge_previous_day
            self.var.sum_interflow = self.var.sum_interflow + self.var.rejected_recharge_interflow

        # for watercycle output of preflow and perc3toGW
        self.var.prefFlow_GW = divideValues(self.var.sum_prefFlow, self.var.sum_prefFlow + self.var.sum_perc3toGW) * self.var.sum_gwRecharge
        self.var.perc3toGW_GW = divideValues(self.var.sum_perc3toGW, self.var.sum_prefFlow + self.var.sum_perc3toGW) * self.var.sum_gwRecharge

        if self.var.modflow:
            # computing leakage from rivers (if modflow coupling is used)

            # leakage depends on water bodies storage, water bodies fraction and modflow saturated area
            # no leakage where more than 25 % of the ModFlow cells are saturated (capriseindex > 0.25) - except with the
            # seepage scheme (modflow_seepage): the leaked water comes back as outflow -> seepage pond (evaporation,
            # overflow), so the shallow floodplain evaporates river water (Tisa 1990-1992: Q -3.4 to -3.7 %)
            # lakes always use the switch without the seepage exception (lakeSwitch, see lake leakage below)
            lakeSwitch = np.where(self.var.capriseindex <= 0.25, 1., 0.)
            saturatedSwitch = 1. if self.var.seepageOn else lakeSwitch
            self.var.riverbedExchangeM = np.minimum(self.var.leakageriver_factor * np.maximum(self.var.fracVegCover[5], 0) *
                                                    saturatedSwitch,
                                                    0.80 * self.var.readAvlChannelStorageM)  # leakage in m/d
            self.var.riverbedExchangeM = np.where(self.var.riverbedExchangeM > self.var.InvCellArea,
                                                       self.var.riverbedExchangeM, 0)  # to avoid too small values

            # if there is a lake in this cell, there is no leakage
            if checkOption('includeWaterBodies'):
                self.var.riverbedExchangeM = np.where(self.var.waterBodyID > 0, 0., self.var.riverbedExchangeM)
            self.var.riverbedExchangeM3 = self.var.riverbedExchangeM * self.var.cellArea  # converting leakage in m3
            # self.var.riverbedExchangeM3 is then removed from river storage in routing_kinematic module

            # adding leakage from river to the groundwater recharge
            self.var.sum_gwRecharge += self.var.riverbedExchangeM

            self.var.leakageIntoGw = self.var.leakageCanals_M * (1 - self.var.capriseindex)
            self.var.leakageIntoRunoff = self.var.leakageCanals_M * self.var.capriseindex
            self.var.sum_gwRecharge += self.var.leakageIntoGw




            if checkOption('includeWaterBodies'):

                # cells of the water bodies, their outlet and area (once; lakes_reservoirs.initial runs after initial)
                if not hasattr(self, 'lakeCells'):
                    self.lake_leakage_init()
                if self.lakeCells.size > 0:
                    # lakes variable need to be extended to their area and not only to the outlet:
                    # storage of the outlet [m3] / area of the water body [m2] in each cell of it [m]
                    # (outlet cells are fixed: before 2026-11-03 searched every day by storage > 0, a dry water body
                    # gave cell 0)
                    pos = self.lakePos
                    typ = self.var.waterBodyTypTemp[self.lakeOutlet][pos]
                    isLake = (typ == 1) | (typ == 6)  # wetlands (type 6) are calculated as lakes
                    isRes = (typ != 0) & ~isLake
                    lakestor_id = np.copy(self.var.lakeStorage)
                    resstor_id = np.copy(self.var.resStorage)
                    lakestor_id[self.lakeCells[isLake]] = (self.var.lakeStorage[self.lakeOutlet] / self.lakeArea)[pos[isLake]]
                    resstor_id[self.lakeCells[isRes]] = (self.var.resStorage[self.lakeOutlet] / self.lakeArea)[pos[isRes]]

                    # Gathering lakes and reservoirs in the same array
                    lakeResStorage = np.where(self.var.waterBodyTypTemp == 0, 0., np.where(np.isin(self.var.waterBodyTypTemp, (1, 6)), lakestor_id, resstor_id))  # in meter

                    minlake = np.maximum(0., 0.98 * lakeResStorage)  # reasonable but arbitrary limit

                    # leakage depends on water bodies storage, water bodies fraction and modflow saturated area
                    # no lake leakage where more than 25 % of the ModFlow cells are saturated, also with the seepage
                    # scheme: lakes in saturated areas are fed by the groundwater rather than losing water to it
                    # (with the seepage exception as for rivers, Tisa 1990: lakes leak 0.05 m/day, lake storage -57 %)
                    lakebedExchangeM_temp = np.minimum(self.var.leakagelake_factor * np.maximum(self.var.fracVegCover[5], 0) *
                                                       lakeSwitch, minlake)  # leakage in m/d

                    # Now, leakage is converted again from the lake/reservoir area to the outlet to be removed from the
                    # lake/reservoir store: sum of the leakage [m3] of the cells of each water body, at its outlet
                    self.var.lakebedExchangeM = np.zeros(np.shape(self.var.cellArea))
                    self.var.lakebedExchangeM[self.lakeOutlet] = np.bincount(
                        self.lakePos, weights=(lakebedExchangeM_temp * self.var.cellArea)[self.lakeCells],
                        minlength=self.lakeOutlet.size)  # in m3
                    self.var.lakebedExchangeM = self.var.lakebedExchangeM / self.var.MtoM3  # in meter

                    # compressed version for lakes and reservoirs
                    lakeExchangeM = np.compress(self.var.compress_LR, self.var.lakebedExchangeM)

                    # substract from the lake and the reservoir arrays: lakes_reservoirs.py runs the lake and the
                    # reservoir routine for all water bodies and picks the result by waterBodyTypCTemp, the value
                    # in the array of the other type is not used (same in water_demand.py for the abstractions)
                    self.var.lakeStorageC = self.var.lakeStorageC - lakeExchangeM * self.var.MtoM3C
                    self.var.lakeVolumeM3C = self.var.lakeVolumeM3C - lakeExchangeM * self.var.MtoM3C
                    self.var.reservoirStorageM3C = self.var.reservoirStorageM3C - lakeExchangeM * self.var.MtoM3C

                    # and from the combined one for waterbalance issues
                    self.var.lakeResStorageC = self.var.lakeResStorageC - lakeExchangeM * self.var.MtoM3C
                    self.var.lakeResStorage = globals.inZero.copy()
                    np.put(self.var.lakeResStorage, self.var.decompress_LR, self.var.lakeResStorageC)

                    # adding leakage from lakes and reservoirs to the groundwater recharge
                    self.var.sum_gwRecharge += lakebedExchangeM_temp
        
        if self.var.includeWastewaterPits:
            self.var.sum_gwRecharge += self.var.pitLatrinToGW

        # water of land cover stores that lost their land (moveLandcoverStorage), once on the day of the change
        if np.any(self.var.landcoverChangeToGW):
            self.var.sum_gwRecharge += self.var.landcoverChangeToGW
            self.var.landcoverChangeToGW = globals.inZero.copy()
            
        soilVars = ['w1','w2','w3','theta1','theta2','theta3']
        for variable in soilVars:
                vars(self.var)["sum_" + variable] = globals.inZero.copy()
                for No in coversSoil:
                    vars(self.var)["sum_" + variable] += self.var.fracVegCover[No] * vars(self.var)[variable][No]

        self.var.sum_topwater = self.var.fracVegCover[2] * self.var.topwater
        self.var.totalET = self.var.sum_actTransTotal + self.var.sum_actBareSoilEvap + self.var.sum_openWaterEvap + self.var.sum_interceptEvap + self.var.snowEvap + self.var.addtoevapotrans
        # addtoevapotrans: part of water demand which is lost due to evaporation
        # (added to totalPotET of paddy and non paddy above -> included in sum_totalPotET)
        self.var.sum_soil = self.var.sum_w1 + self.var.sum_w2 + self.var.sum_w3 + self.var.sum_topwater
        self.var.totalSto = self.var.SnowCover + self.var.sum_interceptStor + self.var.sum_soil
        if self.var.seepageOn:
            # MODFLOW seepage scheme (soil.py), cell means: seepage pond (land storage), seepage, its evaporation (in
            # sum_openWaterEvap -> totalET) and the capillary rise from the aquifer (taken from MODFLOW, transient.py)
            for variable in ['seepagePond', 'seepage', 'seepageEvap', 'capRiseFromAquifer']:
                vars(self.var)["sum_" + variable] = globals.inZero.copy()
                for No in coversSoil:
                    vars(self.var)["sum_" + variable] += self.var.fracVegCover[No] * vars(self.var)[variable][No]
            self.var.totalSto = self.var.totalSto + self.var.sum_seepagePond
            # pond overflow into the soil and to direct runoff, cell means (outputs)
            self.var.pond2soil = globals.inZero.copy()
            self.var.over2river = globals.inZero.copy()
            for No in coversSoil:
                self.var.pond2soil += self.var.fracVegCover[No] * self.var.pondToSoil[No]
                self.var.over2river += self.var.fracVegCover[No] * self.var.pondOverflow[No]

        # leakageIntoRunoff is also added in runoff_concentration
        self.var.sum_runoff = self.var.sum_directRunoff + self.var.sum_interflow + self.var.leakageIntoRunoff

