from django.shortcuts import render, redirect
from django.core.paginator import Paginator
from django.conf import settings
import json
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from .models import Container, Location, ContainerChemicals

from . import models
from .forms import FilterForm, FilterAdminUser

# data = {'admin' : True}

# Ensure minimum roles exist (`Developer` in debug, `User` and `Admin` in production)
def validate_roles(request):
    req_roles = [ "Developer" ] if settings.DEBUG else [ "User", "Admin" ]
    for role_name in req_roles:
        if len(models.Role.objects.filter(name=role_name)) == 0:
            models.Role.objects.create(name=role_name)

# Checks if the user is in the database, adds them if they're not, and returns the user's row from the db
def get_user(request):
    # Make sure necessary roles exist
    validate_roles(request)

    users = models.User.objects

    if settings.DEBUG:
        # If User table is empty, create & return a dev user object. Otherwise, return existing dev user object
        if users.count() == 0:
            role = models.Role.objects.get(name="Developer")
            return users.create(id=0, name="Dev User", email="dev@dev.dev", role=role)
        else:
            return users.get(id=0)

    else:
        # Get user attributes from session
        attr = request.session.get("attributes", {})

        # Get UID from session attributes
        uid = attr.get("uid")
        if not uid:
            raise Exception("UID not found in session attributes.")

        # If UID is not in User table, create & return an object for the user. Otherwise, return user object
        if len(users.filter(id=uid)) == 0:
            # Get preferred full name and email from session attributes
            name = attr.get("displayName")
            email = attr.get("mail")
            if not name:
                raise Exception("Display Name not found in session attributes.")
            if not email:
                raise Exception("Email not found in session attributes.")

            # Get default role
            role = models.Role.objects.get(name="User")

            # Create & return user object from user's data
            return users.create(id=uid, name=name, email=email, role=role)
        else:
            # Return user object
            return users.get(id=uid)

def get_permissions(user):
    allowed_pages = {
        "Developer": ["Index", "Contact", "Log", "Admin", "Debug", "Privacy"],
        "Admin": ["Index", "Contact", "Log", "Admin", "Privacy"],
        "User": ["Index", "Contact", "Privacy"],
    }

    return allowed_pages[user.role.name]


def index(request):
    containers = models.Container.objects.all().order_by("product_name")  # order by container name by default

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "filter":
            form = FilterForm(request.POST)
            if form.is_valid():
                containers = containers.filter(
                    product_name__icontains=form.cleaned_data["container_name"] # case-insensitive container name
                )

                if form.cleaned_data["cas_number"]:
                    # filter by chemical CAS number
                    containers = containers.filter(containerchemicals__chemical_cas__icontains=form.cleaned_data["cas_number"])

                if form.cleaned_data["location"]:
                    # filter by location
                    containers = containers.filter(location__name__icontains=form.cleaned_data["location"])

                if form.cleaned_data["hazard"]:
                    # filter by hazard statement
                    # this needs to be separate because if the hazard is blank, it will filter out all containers that have no hazards
                    containers = containers.filter(hazards__hazard_code__icontains=form.cleaned_data["hazard"])

                if form.cleaned_data["department"]:
                    # filter by department
                    # this needs to be separate because if the department is blank, it will filter out all containers
                    containers = containers.filter(location__department=form.cleaned_data["department"])

                print(containers.all().count())  # for debugging purposes

        elif action == "insert":
            product_name = request.POST.get("name")
            quantity = request.POST.get("quantity")
            location_name = request.POST.get("location")
            # Convert location name to its location id
            try:
                location = models.Location.objects.get(name=location_name)
                if location.has_child():
                    raise models.Location.DoesNotExist
            except models.Location.DoesNotExist:
                form = FilterForm()

                paginator = Paginator(containers, 25)

                page_number = request.GET.get("page")
                page_obj = paginator.get_page(page_number)

                return render(request, "store/index.html", {
                "error": "Please select a valid location.",
                "locations": models.Location.objects.all(),
                "hazards": models.HazardStatement.objects.all(),
                "filter_form": form,
                "page_obj": page_obj,
                "user": get_user(request),
                "locations": Location.objects.filter(is_hidden=False),
            })
            notes = request.POST.get("notes")
            # Department

            # Insert container into database
            new_container = models.Container.objects.create(product_name=product_name,
                                                            notes=notes,
                                                            location=location,
                                                            size=quantity)
            # save inserted container to new_container

            # Loop through all chemicals being added to container
            i = 0
            while f'chemicals[{i}][name]' in request.POST:
                name = request.POST.get(f'chemicals[{i}][name]')

                if name:  # skip empty rows
                    models.ContainerChemicals.objects.create(
                        container=new_container,
                        chemical_cas=request.POST.get(f'chemicals[{i}][cas]'),
                        pubchem_cid=0,
                        quantity=request.POST.get(f'chemicals[{i}][size]') or 0,
                        preferred_unit=request.POST.get(f'chemicals[{i}][unit]') or "",
                        state_of_matter="unknown",
                        manufacturer=request.POST.get(f'chemicals[{i}][manufacturer]') or "",
                        catalog_number=request.POST.get(f'chemicals[{i}][catalog]') or "",
                    )

                i += 1

            # Get list of hazards
            hazards = request.POST.getlist("hazards")

            # Insert hazards to container
            for hazard in hazards:
                models.ContainerHazards.objects.create(
                    container=new_container,
                    h_code_id=hazard
                )

            form = FilterForm()

        else:
            form = FilterForm()

    else:
        form = FilterForm()

    paginator = Paginator(containers, 25)

    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    data = {
        "filter_form": form,
        "page_obj": page_obj,
        "locations": models.Location.objects.all(),  # Send location model into HTML
        "hazards": models.HazardStatement.objects.all(),
    }
    data["user"] = get_user(request)

    data["admin"] = False   # Temp admin variable for base.html if statements

    return render(request, "store/index.html", data)


def log(request):
    # Prevent non-admin user from entering/typing page URL
    data = {}
    data["user"] = get_user(request)

    if data["user"].role.name == "User":       # Temp if statement figuring out how to implement with roles
        # User is not an admin role
        return redirect('store:index') # store = app_name, index = urlname

    return render(request, "store/log.html", data)


def contact(request):
    data = {
        "email": "chemstores@mtu.edu",
    }
    data["user"] = get_user(request)
    return render(request, "store/contact.html", data)


def admin_index(request):
    # Prevent non-admin user from entering/typing page URL
    data = {}
    data["user"] = get_user(request)

    if data["user"].role.name == "User":       # Temp if statement figuring out how to implement with roles
        # User is not an admin role
        return redirect('store:index') # store = app_name, index = urlname

    return render(request, "store/admin/index.html", data)


def admin_location(request):
    # Prevent non-admin user from entering/typing page URL
    data = {"model": models.Location.objects.all()}
    data["user"] = get_user(request)

    if data["user"].role.name == "User":  # Temp if statement figuring out how to implement with roles
        # User is not an admin role
        return redirect('store:index')  # store = app_name, index = urlname

    return render(request, "store/admin/location.html", data)


def admin_user(request):
    # Prevent non-admin user from entering/typing page URL
    data = {
        "roles": models.Role.objects.all(),  # Send role model into HTML
        "departments": models.Department.objects.all()  # Send department model into HTML
    }
    data["user"] = get_user(request)

    if data["user"].role.name == "User":  # Temp if statement figuring out how to implement with roles
        # User is not an admin role
        return redirect('store:index')  # store = app_name, index = urlname

    users = models.User.objects.all()

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "filter":
            form = FilterAdminUser(request.POST)
            if form.is_valid():
                if form.cleaned_data["name"]:
                    users = users.filter(name__icontains=form.cleaned_data["name"])

                if form.cleaned_data["role"]:
                    users = users.filter(role=form.cleaned_data["role"])
                if form.cleaned_data["department"]:
                    users = users.filter(department=form.cleaned_data["department"])

                data["model"] = users

        elif action == "edit":
            # Bulk edit user fields: name, email, role, department
            # Expecting multiple selected ids in request.POST.getlist('selected') added by the JS
            selected = request.POST.getlist('selected')

            # Fallback to single user_id for compatibility
            if not selected:
                single = request.POST.get('user_id')
                if single:
                    selected = [single]

            if selected:
                # values from form; empty string means "no change" for name/email/role,
                # for department we treat empty string as clearing the department
                name = request.POST.get("name")
                email = request.POST.get("email")
                role_id = request.POST.get("role")
                dept_id = request.POST.get("department")

                for uid in selected:
                    try:
                        user_obj = models.User.objects.get(id=uid)
                    except models.User.DoesNotExist:
                        continue

                    # Apply changes only when a value is present (not None and not empty)
                    if name:
                        user_obj.name = name
                    if email:
                        user_obj.email = email

                    if role_id:
                        try:
                            user_obj.role = models.Role.objects.get(id=role_id)
                        except models.Role.DoesNotExist:
                            pass

                    # Department: if dept_id is provided and non-empty, set it; if explicitly empty string, clear it
                    if dept_id:
                        try:
                            user_obj.department = models.Department.objects.get(id=dept_id)
                        except models.Department.DoesNotExist:
                            user_obj.department = None
                    # If dept_id is blank or not provided, do not change department

                    user_obj.save()

            # After processing, redirect back to the admin_user page to avoid resubmission
            return redirect('store:admin_user')

    else:
        data["model"] = users

    return render(request, "store/admin/user.html", data)


def admin_department(request):
    # Prevent non-admin user from entering/typing page URL
    data = {"model": models.Department.objects.all()}
    data["user"] = get_user(request)

    if data["user"].role.name == "User":  # Temp if statement figuring out how to implement with roles
        # User is not an admin role
        return redirect('store:index')  # store = app_name, index = urlname

    if request.method == "POST":
        # If deletion is requested, a list of selected ids will be in request.POST.getlist('selected')
        selected = request.POST.getlist('selected')
        if selected:
            # Delete all selected departments
            models.Department.objects.filter(id__in=selected).delete()
        else:
            # Otherwise handle add-new behavior
            dept_name = request.POST.get("name")  # "name" matches form field
            if dept_name:                         # Don’t allow blank submissions
                models.Department.objects.create(name=dept_name)    # Add name to table from post request

    return render(request, "store/admin/department.html", data)


def admin_role(request):
    # Prevent non-admin user from entering/typing page URL
    data = {
        "model": models.Role.objects.all()
    }
    data["user"] = get_user(request)

    if data["user"].role.name == "User" or data["user"].role.name == "Admin":  # Temp if statement figuring out how to implement with roles
        # User is not a super admin or developer
        return redirect('store:index')  # store = app_name, index = urlname

    if request.method == "POST":
        # If deletion is requested, a list of selected ids will be in request.POST.getlist('selected')
        selected = request.POST.getlist('selected')
        if selected:
            # Delete all selected roles
            models.Role.objects.filter(id__in=selected).delete()
        else:
            # Otherwise handle add-new behavior
            role_name = request.POST.get("name")  # "name" matches form field
            if role_name:                         # Don't allow blank submissions
                models.Role.objects.create(name=role_name)    # Add name to table from post request

    return render(request, "store/admin/role.html", data)


debug_models = {
    "Container": models.Container,
    "Container Chemicals": models.ContainerChemicals,
    # "Container Hazards": models.ContainerHazards,
    "Department": models.Department,
    "Hazard Pictogram": models.HazardPictogram,
    # "Hazard Precaution": models.HazardPrecaution,
    "Hazard Statement": models.HazardStatement,
    "Location": models.Location,
    "Location Attribute": models.LocationAttribute,
    "Log": models.Log,
    "Precautionary Statement": models.PrecautionaryStatement,
    # "Role": models.Role,
    # "Role Permissions": models.RolePermissions,
    # "Statement Pictogram": models.StatementPictogram,
    "User": models.User,
}


def debug_index(request):
    # Prevent non-admin user from entering/typing page URL
    data = {"models": list(debug_models)}
    data["user"] = get_user(request)

    if data["user"].role.name != "Developer":       # Temp if statement figuring out how to implement with roles
        # User is not a developer
        return redirect('store:index') # store = app_name, index = urlname

    return render(request, "store/debug/index.html", data)


def debug_subpage(request, model_slug):
    # Prevent non-admin user from entering/typing page URL
    model_name = model_slug.replace("-", " ").title()
    data = {
        "model_str": model_name.replace(" ", ""),
        "model": debug_models[model_name].objects.all()
    }
    data["user"] = get_user(request)

    if data["user"].role.name != "Developer":  # Temp if statement figuring out how to implement with roles
        # User is not a developer
        return redirect('store:index')  # store = app_name, index = urlname

    return render(request, f"store/debug/{model_slug}.html", data)


def privacy(request):
    data = {}
    data["user"] = get_user(request)
    return render(request, "store/privacy.html", data)

def update_container(request):
    # only process requests sent using POST
    if request.method == "POST":
        # convert the data sent from js into a python dictionary
        data = json.loads(request.body)

        # get updated container information from the request
        container_id = data.get("id")
        updated_name = data.get("name")
        updated_size = data.get("size")
        updated_location = data.get("location")
        updated_notes = data.get("notes")
        updated_chemicals = data.get("chemicals", [])

        # find the container being edited, or return a 404 error if it doesn't exist
        container = get_object_or_404(Container, pk=container_id)

        # update the container's information
        container.product_name = updated_name
        container.size = updated_size
        container.location = get_object_or_404(Location, pk=updated_location)
        container.location_name = container.location.name  # update the location_name field
        container.notes = updated_notes
        container.save()
        # store the information for all chemicals that were successfully saved
        saved_chemicals = []
        
        # loop through the updated chemicals and either update existing ones or create new ones
        for chem_data in updated_chemicals:
            chem_id = chem_data.get("id")
            # if already has chemical id
            if chem_id:
                chemical = get_object_or_404(
                    ContainerChemicals,
                    pk=chem_id,
                    container=container
                )

                chemical.chemical_cas = chem_data.get("chemical_cas")
                chemical.quantity = chem_data.get("quantity")
                chemical.preferred_unit = chem_data.get("preferred_unit")
                chemical.state_of_matter = chem_data.get("state_of_matter")
                chemical.manufacturer = chem_data.get("manufacturer")
                chemical.catalog_number = chem_data.get("catalog_number")
                chemical.save()

            # if chem id is not provided
            else:
                chemical = ContainerChemicals.objects.create(
                    container=container,
                    chemical_cas=chem_data.get("chemical_cas"),
                    pubchem_cid=1,
                    quantity=chem_data.get("quantity"),
                    preferred_unit=chem_data.get("preferred_unit"),
                    state_of_matter=chem_data.get("state_of_matter"),
                    manufacturer=chem_data.get("manufacturer"),
                    catalog_number=chem_data.get("catalog_number")
                )

            # add saved chemical information to the response list
            saved_chemicals.append({
                "id": chemical.pk,
                "name": chemical.chemical_cas,
                "cas": chemical.chemical_cas,
                "pubchem_cid": chemical.pubchem_cid,
                "quantity": str(chemical.quantity),
                "unit": chemical.preferred_unit,
                "state": chemical.state_of_matter,
                "manufacturer": chemical.manufacturer,
                "catalog": chemical.catalog_number
            })   
        # delete chemicals that were removed
        container.containerchemicals_set.exclude(pk__in=[chem["id"] for chem in saved_chemicals]).delete()   

        # send updated info back to js
        return JsonResponse({
            "status": "success",
            "name": container.product_name,
            "size": container.size,
            "location": str(container.location),
            "location_id": container.location.pk,
            "notes": container.notes,
            "chemicals": saved_chemicals
        })

    return JsonResponse({"error": "Invalid request"}, status=405)
