# -------------------------------------------------------------------------
# Name:        Water supply and utilities module
# Purpose: Manages water supply schemes, utilities, source-sector allocations,
#          and dynamic source-sector abstraction maps.
#
# Author:      CWatM Team
# Created:     09/12/2026
# CWatM is licensed under GNU GENERAL PUBLIC LICENSE Version 3.
# -------------------------------------------------------------------------

import numpy as np
from cwatm.management_modules import globals
from cwatm.management_modules.data_handling import (binding, returnBool, loadmap, 
                                                    readnetcdf2, 
                                                    divideValues, checkOption)
from cwatm.hydrological_modules.water_demand.sector_demand import SECTORS,  SOURCES


class waterdemand_supply:
    """
    Water supply and utilities module: coordinates water supply schemes, utilities,
    and source-sector allocation maps (static and dynamic).
    """

    def __init__(self, model):
        """
        Initialize the water supply module.

        Parameters
        ----------
        model : object
            CWatM model instance
        """
        self.var = model.var
        self.model = model

    def initial(self):
        """
        Initialize parameters, configuration flags, and load initial source-sector
        abstraction maps and utility/supply scheme structures.
        Supports reading netCDF maps with variable name and time.
        """
        self.var.dyn_abstFraction = False
        if 'dynamic_abstractionFraction' in binding:
            self.var.dyn_abstFraction = returnBool('dynamic_abstractionFraction')

        """
            Dynamic abstraction fraction enables includign water supply schemes into the simulation, 
            represented as a spatial representation of source sector abstraction fration, 
            changing over time (e.g., month-year)
            
            Each source will have its own ncdf input file with variables representing the different sectors.
            Date will be handeled as days from '1901-01-01' and will be inspected monthly.
            If current date (parsed as mon-year) was not loaded and is represented in the layer - it should loaded.

            The script take care the sum of fractions for each sectors >= 1, if not -  GW should be inflated so it completes to 1
        """
#SOURCES = ('Desal', 'Channel', 'Lift', 'wwt', 'Lake', 'Res', 'GW')  # order in which the sources are used

        if self.var.using_lift_areas:
            SUBSET_SOURCES = ('Channel', 'Lift', 'Lake', 'Res')
        else:
            SUBSET_SOURCES = ('Channel', 'Lake', 'Res')
        
        if not self.var.dyn_abstFraction:

            for source in SUBSET_SOURCES:
                for sector in SECTORS:
                    var_name = f"swAbstractionFraction_{source}_{sector}"
                    if var_name in binding:
                        data = loadmap(var_name)
                    else:
                        data = globals.inZero.copy() # or appropriate default
            
                    setattr(self.var, var_name, data)

            if self.var.includeDesal:
                for sector in SECTORS:
                    var_name = f"othAbstractionFraction_Desal_{sector}"
                    if var_name in binding:
                        data = loadmap(var_name)
                    else:
                        data = globals.inZero.copy() # or appropriate default
                
                    setattr(self.var, var_name, data)

            if self.var.includeWastewater:
                for sector in SECTORS:
                    var_name = f"wwtAbstractionFraction_Res_{sector}"
                    if var_name in binding:
                        data = loadmap(var_name)
                    else:
                        data = globals.inZero.copy() # or appropriate default
                
                    setattr(self.var, var_name, data)
           
            # groundwater abstraction fraction per sector: 1 without limitAbstraction, maps otherwise

            for sector in SECTORS:
                var_name = f"gwAbstractionFraction_{sector}"
                
                if var_name in binding:
                    if not self.var.limitAbstraction:
                        data = 1 + globals.inZero.copy()
                    else:
                        data = loadmap(var_name)

                elif not self.var.limitAbstraction:
                    data = 1 + globals.inZero.copy()
                else:
                    data = globals.inZero.copy() # or appropriate default
                
                setattr(self.var, var_name, data)

        else:
            """
                Load dynamic abstraction fraction maps - default per date or first maps

            """
            
            wd_date = globals.dateVar['currDate']
            time_selector = 'nearest'


            for source in SUBSET_SOURCES:
                for sector in SECTORS:
                    var_name = f"swAbstractionFraction_{source}_{sector}"
                    if var_name in binding:
                        data, self.var.iniDate_waterSupply = readnetcdf2(f'swAbstractionFraction_{source}', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=True)
                    setattr(self.var, var_name, data)

            if self.var.includeDesal:
                for sector in SECTORS:
                    var_name = f"othAbstractionFraction_Desal_{sector}"
                    if var_name in binding:
                        data = readnetcdf2('othAbstractionFraction_Desal', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)

                    setattr(self.var, var_name, data)

            if self.var.includeWastewater:
                for sector in SECTORS:
                    var_name = f"wwtAbstractionFraction_Res_{sector}"
                    if var_name in binding:
                        data = readnetcdf2('wwtAbstractionFraction_Res', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)

                    setattr(self.var, var_name, data)
           
            # groundwater abstraction fraction per sector: 1 without limitAbstraction, maps otherwise
            for sector in SECTORS:
                var_name = f"gwAbstractionFraction_{sector}"
                
                if var_name in binding:
                    if not self.var.limitAbstraction:
                        data = 1 + globals.inZero.copy()
                    else:
                        data = readnetcdf2('gwAbstractionFraction', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)

                elif not self.var.limitAbstraction:
                    data = 1 + globals.inZero.copy()
                else:
                    data = globals.inZero.copy() # or appropriate default
                
                setattr(self.var, var_name, data)

    def dynamic(self, wd_date):
        """
        Dynamic execution for water supply schemes, utilities, and dynamic source-sector
        abstraction maps per time step (enabling dynamic map loading).
        call only if a new month
        """
        time_selector = 'before'
        
        if self.var.using_lift_areas:
            SUBSET_SOURCES = ('Channel', 'Lift', 'Lake', 'Res')
        else:
            SUBSET_SOURCES = ('Channel', 'Lake', 'Res')

        if wd_date > self.var.iniDate_waterSupply:
            for source in SUBSET_SOURCES:
                for sector in SECTORS:
                    var_name = f"swAbstractionFraction_{source}_{sector}"
                    if var_name in binding:
                        data = readnetcdf2(f'swAbstractionFraction_{source}', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)
                    setattr(self.var, var_name, data)

            if self.var.includeDesal:
                for sector in SECTORS:
                    var_name = f"othAbstractionFraction_Desal_{sector}"
                    if var_name in binding:
                        data = readnetcdf2('othAbstractionFraction_Desal', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)

                    setattr(self.var, var_name, data)

            if self.var.includeWastewater:
                for sector in SECTORS:
                    var_name = f"wwtAbstractionFraction_Res_{sector}"
                    if var_name in binding:
                        data = readnetcdf2('wwtAbstractionFraction_Res', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)

                    setattr(self.var, var_name, data)
            
            # groundwater abstraction fraction per sector: 1 without limitAbstraction, maps otherwise
            for sector in SECTORS:
                var_name = f"gwAbstractionFraction_{sector}"
                    
                if var_name in binding:
                    if not self.var.limitAbstraction:
                        data = 1 + globals.inZero.copy()
                    else:
                        data = readnetcdf2('gwAbstractionFraction', date=wd_date, useDaily='monthly', value=f'{sector.lower()}', select=time_selector, return_date=False)

                elif not self.var.limitAbstraction:
                    data = 1 + globals.inZero.copy()
                else:
                    data = globals.inZero.copy() # or appropriate default
                    
                setattr(self.var, var_name, data)

